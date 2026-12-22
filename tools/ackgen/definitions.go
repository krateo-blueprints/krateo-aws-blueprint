package main

import (
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"strings"
)

// Every operator has a companion chart with its definitions (CRDs), krateo-aws-ack-<service>-crds.
//
// Why not leave them to the upstream chart's crds/ directory: Helm installs what is in crds/ once and
// never updates it, and so does Krateo. After an upgrade the new operator runs with old definitions and
// Kubernetes drops every field they don't know, without an error. Measured with ec2-chart 1.15.2 ->
// 1.28.0: securityGroupRefs was missing, so a machine would have been created without its firewall.
//
// Why not as templates in the wrapper itself: the dependency still has them in crds/, and Krateo refuses
// a chart that renders the same object twice.

const (
	// sharedDefinitions is the chart with the definitions that every ACK chart ships as well.
	sharedDefinitions = "krateo-aws-ack-shared-crds"
	sharedPrefix      = "services.k8s.aws_"
	// versionAnnotation says which ACK release a definition in the cluster comes from. The operator chart
	// reads it: what counts is what is installed, not what an index offers.
	versionAnnotation = "krateo.io/definitions-version"
	// chartAnnotation names the chart a definition comes from, so the Marketplace can say which one is too old.
	chartAnnotation = "krateo.io/definitions-chart"
)

func definitionsDir(root, chart string) string { return filepath.Join(root, chart, "files", "crds") }

// definitionNames lists the CRD names (plural.group) a definitions chart carries, sorted. Upstream names
// the files <group>_<plural>.yaml.
func definitionNames(root, chart string) ([]string, error) {
	files, err := filepath.Glob(filepath.Join(definitionsDir(root, chart), "*.yaml"))
	if err != nil {
		return nil, err
	}
	if len(files) == 0 {
		return nil, fmt.Errorf("%s has no definitions: run the generator with -fetch-definitions", chart)
	}
	var names []string
	for _, f := range files {
		group, plural, ok := strings.Cut(strings.TrimSuffix(filepath.Base(f), ".yaml"), "_")
		if !ok {
			return nil, fmt.Errorf("%s: expected <group>_<plural>.yaml", f)
		}
		names = append(names, plural+"."+group)
	}
	sort.Strings(names)
	return names, nil
}

// annotate adds the annotations a definition needs in a chart: kept on removal, because deleting a
// definition deletes every object of its kind and with them the resources in AWS.
func annotate(crd, chart, version string) (string, error) {
	const at = "\n  annotations:\n"
	if strings.Count(crd, at) != 1 {
		return "", fmt.Errorf("expected exactly one metadata.annotations")
	}
	add := at + "    helm.sh/resource-policy: keep\n" +
		fmt.Sprintf("    %s: %s\n", chartAnnotation, chart) +
		fmt.Sprintf("    %s: %q\n", versionAnnotation, version)
	return strings.Replace(crd, at, add, 1), nil
}

// fetchDefinitions downloads every pinned upstream chart and writes its definitions. It is the only step
// that needs the network; its result is committed, so an update shows every changed field in review.
func fetchDefinitions(list *operatorList, root string) error {
	shared := map[string]map[string][]string{} // file -> content -> services
	for _, c := range list.Controllers {
		tmp, err := os.MkdirTemp("", "ackgen-crds-")
		if err != nil {
			return err
		}
		defer os.RemoveAll(tmp)
		if out, err := runHelm("pull", ackChartRepo+"/"+c.Service+"-chart", "--version", c.Version, "--untar", "--untardir", tmp); err != nil {
			return fmt.Errorf("%s %s: %v\n%s", c.Service, c.Version, err, out)
		}
		files, err := filepath.Glob(filepath.Join(tmp, "*", "crds", "*.yaml"))
		if err != nil {
			return err
		}
		own := map[string]string{}
		for _, f := range files {
			b, err := os.ReadFile(f)
			if err != nil {
				return err
			}
			name := filepath.Base(f)
			if strings.HasPrefix(name, sharedPrefix) {
				if shared[name] == nil {
					shared[name] = map[string][]string{}
				}
				shared[name][string(b)] = append(shared[name][string(b)], c.Service)
				continue
			}
			if own[name], err = annotate(string(b), definitionsChartName(c.Service), c.Version); err != nil {
				return fmt.Errorf("%s: %s: %w", c.Service, name, err)
			}
		}
		if len(own) == 0 {
			return fmt.Errorf("%s: the upstream chart has no definitions of its own", c.Service)
		}
		if err := writeDefinitionFiles(definitionsDir(root, definitionsChartName(c.Service)), own); err != nil {
			return err
		}
	}
	common := map[string]string{}
	for name, variants := range shared {
		best := ""
		for content, services := range variants {
			if best == "" || len(services) > len(variants[best]) || (len(services) == len(variants[best]) && content < best) {
				best = content
			}
		}
		for content, services := range variants {
			if content != best {
				fmt.Printf("note: %s differs in %s; the variant of %d operators is used\n", name, strings.Join(services, ", "), len(variants[best]))
			}
		}
		var err error
		if common[name], err = annotate(best, sharedDefinitions, sharedVersion(list)); err != nil {
			return fmt.Errorf("%s: %w", name, err)
		}
	}
	return writeDefinitionFiles(definitionsDir(root, sharedDefinitions), common)
}

// writeDefinitionFiles replaces the directory, so a definition that upstream dropped leaves the chart too.
func writeDefinitionFiles(dir string, files map[string]string) error {
	if err := os.RemoveAll(dir); err != nil {
		return err
	}
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return err
	}
	for name, content := range files {
		if err := os.WriteFile(filepath.Join(dir, name), []byte(content), 0o644); err != nil {
			return err
		}
	}
	return nil
}

// definitionsFiles is what the generator writes in a definitions chart, besides files/crds.
var definitionsFiles = []struct{ tmpl, dst string }{
	{"definitions-chart.yaml.tmpl", "Chart.yaml"},
	{"definitions-values.yaml.tmpl", "values.yaml"},
	{"definitions-values.schema.json.tmpl", "values.schema.json"},
	{"definitions-readme.md.tmpl", "README.md"},
	{"definitions-crds.yaml.tmpl", "templates/crds.yaml"},
	{"once.yaml.tmpl", "templates/once.yaml"},
}

func writeDefinitions(dir string, data operatorData) error {
	data.Marker = filepath.Base(dir)
	return writeFiles(dir, definitionsFiles, data)
}

func writeFiles(dir string, files []struct{ tmpl, dst string }, data operatorData) error {
	for _, f := range files {
		dst := filepath.Join(dir, f.dst)
		if err := os.MkdirAll(filepath.Dir(dst), 0o755); err != nil {
			return err
		}
		if err := renderAny(f.tmpl, dst, data); err != nil {
			return err
		}
	}
	return nil
}
