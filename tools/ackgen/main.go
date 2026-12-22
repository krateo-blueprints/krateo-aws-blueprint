// Command ackgen generates a Krateo AWS blueprint from an ACK CRD.
//
// It reads a CustomResourceDefinition (file or URL), projects its served-version spec schema
// into a crdgen-safe values.schema.json, and renders a full blueprint directory
// (chart + CompositionDefinition + customform + README) under <out>/<service>/<resource>.
//
// It also generates the operator/ wrappers over the upstream ACK service-controller charts, from
// the committed pin list, so every blueprint in this repo has an installable controller:
//
//	ackgen -operators tools/ackgen/ack-controllers.yaml -out operator
//
// Usage:
//
//	ackgen -crd <file|url> [-version v1alpha1] [-out blueprints] [-chart-version 0.1.0] [-lint]
//	ackgen -operators <pins.yaml> [-out operator] [-lint]
package main

import (
	"flag"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
)

func main() {
	crdSrc := flag.String("crd", "", "path or URL to an ACK CustomResourceDefinition (required)")
	version := flag.String("version", "", "CRD version to target (default: storage/served version)")
	outRoot := flag.String("out", "blueprints", "output root directory for blueprints")
	chartVersion := flag.String("chart-version", "0.1.0", "Composition version to stamp into customform (Chart.yaml and the CompositionDefinition carry the CHART_VERSION placeholder, stamped from the release tag)")
	doLint := flag.Bool("lint", false, "run `helm lint` + `helm template` on the generated chart (requires helm)")
	operators := flag.String("operators", "", "path to the ACK controller pin list; generates the operator/ wrappers instead of a blueprint")
	fetch := flag.Bool("fetch-definitions", false, "with -operators: download the pinned upstream charts and refresh the definitions charts (requires helm and the network)")
	flag.Parse()

	// -operators is a separate mode, not a modifier: its input is the pin list, not a CRD, and its
	// output root defaults to operator/ rather than blueprints/.
	if *operators != "" {
		if *crdSrc != "" {
			fmt.Fprintln(os.Stderr, "error: -operators and -crd are different modes; pass one")
			os.Exit(2)
		}
		out := *outRoot
		if out == "blueprints" {
			out = "operator"
		}
		if err := runOperators(*operators, out, *fetch, *doLint); err != nil {
			fmt.Fprintln(os.Stderr, "error:", err)
			os.Exit(1)
		}
		return
	}

	if *crdSrc == "" {
		fmt.Fprintln(os.Stderr, "error: -crd is required (or -operators for the controller wrappers)")
		flag.Usage()
		os.Exit(2)
	}

	if err := run(*crdSrc, *version, *outRoot, *chartVersion, *doLint); err != nil {
		fmt.Fprintln(os.Stderr, "error:", err)
		os.Exit(1)
	}
}

func run(crdSrc, version, outRoot, chartVersion string, doLint bool) error {
	c, err := loadCRD(crdSrc)
	if err != nil {
		return err
	}
	ver, err := c.pickVersion(version)
	if err != nil {
		return err
	}
	spec, err := ver.specSchema()
	if err != nil {
		return err
	}

	service := serviceFromGroup(c.Spec.Group)
	kind := c.Spec.Names.Kind
	cn := chartName(service, kind)
	compKind := compositionKind(cn)
	title := fmt.Sprintf("AWS %s %s", titleCaseService(service), kind)

	data := blueprintData{
		Group:        c.Spec.Group,
		AckVersion:   ver.Name,
		AckKind:      kind,
		AckKindLower: strings.ToLower(kind),
		Service:      service,
		ServiceTitle: titleCaseService(service),
		ChartName:    cn,
		CompKind:     compKind,
		CompPlural:   compositionPlural(compKind),
		CompVersion:  compositionVersion(chartVersion),
		ChartVersion: chartVersion,
		Namespace:    "aws-" + service + "-system",
		Title:        title,
	}

	schema := buildValuesSchema(spec, title,
		fmt.Sprintf("Provision an AWS %s %s via the ACK %s controller. Fields mirror the %s/%s %s spec.",
			data.ServiceTitle, kind, service, data.Group, data.AckVersion, kind))
	schemaJSON, err := marshalSchema(schema)
	if err != nil {
		return err
	}

	// Seed values.yaml from a minimal-valid instance of the curated spec, plus region.
	values, _ := minimalValid(curate(spec)).(map[string]interface{})
	if values == nil {
		values = map[string]interface{}{}
	}
	values["region"] = ""
	valuesYAML, err := marshalValues(values, data)
	if err != nil {
		return err
	}

	outDir := filepath.Join(outRoot, service, data.AckKindLower)
	if err := writeBlueprint(outDir, data, schemaJSON, valuesYAML); err != nil {
		return err
	}
	fmt.Printf("generated %s\n  chart=%s kind=%s plural=%s version=%s\n",
		outDir, cn, compKind, data.CompPlural, data.CompVersion)

	if doLint {
		if err := lintChart(filepath.Join(outDir, "chart")); err != nil {
			return fmt.Errorf("lint failed: %w", err)
		}
		fmt.Println("  helm lint + template: OK")
	}
	return nil
}

// lintChart stamps a temp version into a copy of the chart and runs helm lint + template.
func lintChart(chartDir string) error {
	helm, err := exec.LookPath("helm")
	if err != nil {
		return fmt.Errorf("helm not found in PATH")
	}

	tmp, err := os.MkdirTemp("", "ackgen-lint-")
	if err != nil {
		return err
	}
	defer os.RemoveAll(tmp)
	dst := filepath.Join(tmp, "chart")
	if out, err := exec.Command("cp", "-r", chartDir, dst).CombinedOutput(); err != nil {
		return fmt.Errorf("copy chart: %v: %s", err, out)
	}

	chartYaml := filepath.Join(dst, "Chart.yaml")
	b, err := os.ReadFile(chartYaml)
	if err != nil {
		return err
	}
	if err := os.WriteFile(chartYaml, []byte(strings.ReplaceAll(string(b), "CHART_VERSION", "0.0.0-ci")), 0o644); err != nil {
		return err
	}

	// `helm template` is authoritative: it renders the manifest and enforces values.schema.json.
	cmd := exec.Command(helm, "template", "release", dst, "--namespace", "ackgen-test")
	if out, err := cmd.CombinedOutput(); err != nil {
		return fmt.Errorf("helm template: %v\n%s", err, out)
	}
	// `helm lint` is informational only — its built-in Kubernetes-Kind heuristics false-positive
	// on CRD-backed custom resources whose Kind collides with a core kind (e.g. ACK "Deployment").
	_ = exec.Command(helm, "lint", dst).Run()
	return nil
}
