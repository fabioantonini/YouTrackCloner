# YouTrackCloner
Utility to clone YouTrack project with all the custom fields

Phase 1 (cloning schema from an existing YT project)
ython youtrack_import.py --base https://fabioantonini.youtrack.cloud --token <TOKEN> --clone-from NETKB --short NETKB2 --name "NETKB2 Project" --attach-mode auto --owned-mode simulate --trace-attach --force-text-on-fail


curl -s -H "Authorization: Bearer $TOKEN" ` "$BASE/api/admin/projects?query=NETKB2&fields=id,shortName,name" | jq
