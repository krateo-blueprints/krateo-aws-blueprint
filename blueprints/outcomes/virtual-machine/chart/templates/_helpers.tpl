{{- define "vm.name" -}}
{{- .Release.Name | trunc 50 | trimSuffix "-" -}}
{{- end -}}

{{- define "vm.meta" -}}
namespace: {{ .Release.Namespace }}
annotations:
  services.k8s.aws/region: {{ .Values.region | quote }}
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
