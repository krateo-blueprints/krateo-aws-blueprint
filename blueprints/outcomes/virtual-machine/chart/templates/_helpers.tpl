{{- define "vm.name" -}}
{{- .Release.Name | trunc 50 | trimSuffix "-" -}}
{{- end -}}

{{- define "vm.meta" -}}
namespace: {{ .Release.Namespace }}
annotations:
  services.k8s.aws/region: {{ .Values.region | quote }}
{{ include "vm.labels" . }}
{{- end -}}

{{- define "vm.labels" -}}
labels:
  app.kubernetes.io/managed-by: {{ .Release.Service }}
  app.kubernetes.io/part-of: aws-virtual-machine
  krateo.io/composition: {{ .Release.Name | trunc 63 | trimSuffix "-" }}
{{- end -}}

{{- define "vm.tags" -}}
tags:
  - key: Name
    value: {{ include "vm.name" . | quote }}
  - key: krateo-composition
    value: {{ printf "%s/%s" .Release.Namespace .Release.Name | quote }}
{{- end -}}

{{- /* What a machine is created with and can't be changed later. Written on the Instance, compared on every later render. */ -}}
{{- define "vm.createdWith" -}}
aws-virtual-machine.krateo.io/region: {{ .Values.region | quote }}
aws-virtual-machine.krateo.io/operating-system: {{ .Values.operatingSystem | quote }}
aws-virtual-machine.krateo.io/size: {{ .Values.size | quote }}
aws-virtual-machine.krateo.io/disk-gib: {{ int .Values.diskGiB | quote }}
aws-virtual-machine.krateo.io/ssh-key: {{ .Values.sshPublicKey | sha256sum | trunc 16 | quote }}
{{- end -}}

{{- /*
Refuse a changed field that can't be changed, and leave the running machine as it is. Another region would mean new, empty
objects there while the old machine keeps running and costing money; a new key would not lock the old one out.
`helm template` sees no cluster: no check.
*/ -}}
{{- define "vm.refuseChanges" -}}
{{- /* The network exists before the machine, also when creating the machine failed. */ -}}
{{- $net := lookup "ec2.services.k8s.aws/v1alpha1" "VPC" .Release.Namespace (include "vm.name" .) -}}
{{- if $net -}}
{{- $was := get ($net.metadata.annotations | default dict) "services.k8s.aws/region" -}}
{{- if and $was (ne $was .Values.region) -}}
{{- fail (printf "the region can't be changed after creation: this machine has %s. Set it back to that. Create a new machine there and copy your data" $was) -}}
{{- end -}}
{{- end -}}
{{- $old := lookup "ec2.services.k8s.aws/v1alpha1" "Instance" .Release.Namespace (include "vm.name" .) -}}
{{- if $old -}}
{{- $had := $old.metadata.annotations | default dict -}}
{{- $set := include "vm.createdWith" . | fromYaml -}}
{{- $p := "aws-virtual-machine.krateo.io/" -}}
{{- $fields := list
  (list "region" "the region" "Create a new machine there and copy your data")
  (list "operating-system" "the operating system" "Create a new machine and copy your data")
  (list "size" "the size" "Create a new machine in that size and copy your data")
  (list "disk-gib" "the disk size" "Create a new machine with that disk and copy your data") -}}
{{- range $fields -}}
{{- $k := printf "%s%s" $p (index . 0) -}}
{{- if not (hasKey $had $k) -}}
{{- fail (printf "can't tell what this machine was created with: the annotation %s is missing on its Instance. Put it back, with the value the machine was created with" $k) -}}
{{- end -}}
{{- if ne (get $had $k) (get $set $k) -}}
{{- fail (printf "%s can't be changed after creation: this machine has %s. Set it back to that. %s" (index . 1) (get $had $k) (index . 2)) -}}
{{- end -}}
{{- end -}}
{{- $k := printf "%sssh-key" $p -}}
{{- if not (hasKey $had $k) -}}
{{- fail (printf "can't tell what this machine was created with: the annotation %s is missing on its Instance. Put it back, with the value the machine was created with" $k) -}}
{{- end -}}
{{- if ne (get $had $k) (get $set $k) -}}
{{- fail "the SSH key can't be changed here: the old key would still open the machine. Set it back, and change the key on the machine itself, in ~/.ssh/authorized_keys" -}}
{{- end -}}
{{- end -}}
{{- end -}}

{{- /* The range must be a network, as AWS stores it: 203.0.113.7/24 would come back as 203.0.113.0/24. */ -}}
{{- define "vm.cidr" -}}
{{- $cidr := required "allowedCidr is required: the IPv4 range allowed to reach SSH" .Values.allowedCidr -}}
{{- $parts := splitList "/" $cidr -}}
{{- $ip := 0 -}}
{{- range splitList "." (index $parts 0) -}}
{{- if gt (atoi .) 255 -}}{{- fail (printf "allowedCidr %s is not an IPv4 range: each number is at most 255" $cidr) -}}{{- end -}}
{{- $ip = add (mul $ip 256) (atoi .) -}}
{{- end -}}
{{- $size := 1 -}}
{{- range until (int (sub 32 (atoi (index $parts 1)))) -}}{{- $size = mul $size 2 -}}{{- end -}}
{{- $net := sub $ip (mod $ip $size) -}}
{{- if ne (int64 $net) (int64 $ip) -}}
{{- fail (printf "allowedCidr %s is not a range: use %d.%d.%d.%d/%s for the whole range, or %s/32 for this one address" $cidr (div $net 16777216) (mod (div $net 65536) 256) (mod (div $net 256) 256) (mod $net 256) (index $parts 1) (index $parts 0)) -}}
{{- end -}}
{{- $cidr -}}
{{- end -}}
