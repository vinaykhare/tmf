# Password handling for the component's Postgres.
#
# `helm upgrade` re-renders every template, and `randAlphaNum` would return a new
# value each time - while the PVC keeps the password the server was initialised
# with. The result is "password authentication failed". So the password is
# resolved once and then reused:
#
#   1. an explicit .Values.postgres.password, if set, always wins;
#   2. otherwise the password already stored in the release's Secret is reused;
#   3. otherwise a new one is generated.
#
# `lookup` reads the live object, so step 2 only has an effect on upgrade.
{{- define "service-catalog.dbPassword" -}}
{{- $secretName := printf "%s-%s-db" .Release.Name .Values.component.name -}}
{{- if .Values.postgres.password -}}
{{- .Values.postgres.password -}}
{{- else -}}
{{- $existing := lookup "v1" "Secret" .Release.Namespace $secretName -}}
{{- if and $existing $existing.data -}}
{{- index $existing.data "password" | b64dec -}}
{{- else -}}
{{- randAlphaNum 24 -}}
{{- end -}}
{{- end -}}
{{- end -}}
