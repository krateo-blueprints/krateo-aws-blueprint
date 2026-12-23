{{- define "pg.name" -}}
{{- .Release.Name | trunc 50 | trimAll "-" -}}
{{- end -}}

{{- define "pg.machine" -}}
{{- required "virtualMachine is required: the name of the AWS virtual machine that uses the database" .Values.virtualMachine -}}
{{- end -}}

{{- /* Unique in the AWS account: two compositions with the same name in different namespaces must never share a database. */ -}}
{{- define "pg.id" -}}
{{- $n := regexReplaceAll "[^a-z0-9]+" .Release.Name "-" | trunc 40 | trimAll "-" -}}
{{- printf "pg-%s-%s" $n (printf "%s/%s" .Release.Namespace .Release.Name | sha256sum | trunc 8) -}}
{{- end -}}

{{- /*
The machine's network: its object's name and its region. Krateo gives a composition's objects a longer name than the person typed and
keeps the typed one in the label krateo.io/composition-name; with plain Helm the names are the same. A database that exists already
keeps the network it was created in. Without a cluster (`helm template`, or Krateo listing a chart's images) every lookup is empty, also
kube-system, which every cluster has: then examples are used.
*/ -}}
{{- define "pg.network" -}}
{{- $machine := include "pg.machine" . -}}
{{- $name := "" -}}{{- $region := "" -}}
{{- $old := lookup "rds.services.k8s.aws/v1alpha1" "DBInstance" .Release.Namespace (include "pg.name" .) -}}
{{- if $old -}}
{{- $name = get ($old.metadata.annotations | default dict) "aws-postgresql.krateo.io/network" -}}
{{- $region = get ($old.metadata.annotations | default dict) "services.k8s.aws/region" -}}
{{- if not (and $name $region) -}}
{{- fail "can't tell which network this database is in: the annotation aws-postgresql.krateo.io/network or services.k8s.aws/region is missing on its DBInstance. Put it back" -}}
{{- end -}}
{{- else if lookup "v1" "Namespace" "" "kube-system" -}}
{{- range (lookup "ec2.services.k8s.aws/v1alpha1" "VPC" .Release.Namespace "").items -}}
{{- $l := .metadata.labels | default dict -}}
{{- if and (eq (get $l "app.kubernetes.io/part-of") "aws-virtual-machine") (eq (get $l "krateo.io/composition-name" | default .metadata.name) $machine) -}}
{{- $name = .metadata.name -}}
{{- $region = get (.metadata.annotations | default dict) "services.k8s.aws/region" -}}
{{- end -}}
{{- end -}}
{{- if not $name -}}
{{- fail "there is no AWS virtual machine with this name in this namespace: create the machine first, or correct virtualMachine" -}}
{{- end -}}
{{- if not $region -}}
{{- fail "can't tell the machine's region: the annotation services.k8s.aws/region is missing on its network" -}}
{{- end -}}
{{- else -}}
{{- $name = $machine -}}{{- $region = "eu-central-1" -}}
{{- end -}}
name: {{ $name | quote }}
region: {{ $region | quote }}
{{- end -}}

{{- define "pg.region" -}}
{{- get (include "pg.network" . | fromYaml) "region" -}}
{{- end -}}

{{- define "pg.labels" -}}
labels:
  app.kubernetes.io/managed-by: {{ .Release.Service }}
  app.kubernetes.io/part-of: aws-postgresql
  krateo.io/composition: {{ .Release.Name | trunc 63 | trimAll "-" }}
  aws-postgresql.krateo.io/machine: {{ include "pg.machine" . }}
{{- end -}}

{{- define "pg.meta" -}}
namespace: {{ .Release.Namespace }}
annotations:
  services.k8s.aws/region: {{ include "pg.region" . | quote }}
{{ include "pg.labels" . }}
{{- end -}}

{{- define "pg.tags" -}}
tags:
  - key: Name
    value: {{ include "pg.name" . | quote }}
  - key: krateo-composition
    value: {{ printf "%s/%s" .Release.Namespace .Release.Name | quote }}
{{- end -}}

{{- /* Refuse what AWS can't do or what would replace the database, and leave the running one as it is. */ -}}
{{- define "pg.refuse" -}}
{{- $machine := include "pg.machine" . -}}
{{- $old := lookup "rds.services.k8s.aws/v1alpha1" "DBInstance" .Release.Namespace (include "pg.name" .) -}}
{{- if $old -}}
{{- if ne (get ($old.metadata.labels | default dict) "aws-postgresql.krateo.io/machine") $machine -}}
{{- fail "virtualMachine can't be changed after creation. Set it back to the machine this database was created for: its DBInstance has that in the label aws-postgresql.krateo.io/machine" -}}
{{- end -}}
{{- if lt (int .Values.storageGiB) (int $old.spec.allocatedStorage) -}}
{{- fail "storageGiB can't shrink: AWS only lets a database's storage grow. Set it back to at least what the database has now" -}}
{{- end -}}
{{- end -}}
{{- /* Both databases would want the same two address ranges in the machine's network. */ -}}
{{- range (lookup "ec2.services.k8s.aws/v1alpha1" "Subnet" .Release.Namespace "").items -}}
{{- $l := .metadata.labels | default dict -}}
{{- if and (eq (get $l "app.kubernetes.io/part-of") "aws-postgresql") (eq (get $l "aws-postgresql.krateo.io/machine") $machine) (ne (get (.metadata.annotations | default dict) "meta.helm.sh/release-name") $.Release.Name) -}}
{{- fail "this machine already has a database, and a machine can have one. Create another database inside it with CREATE DATABASE, or use another machine" -}}
{{- end -}}
{{- end -}}
{{- end -}}
