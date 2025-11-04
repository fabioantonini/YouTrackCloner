# YouTrackCloner
Utility to clone YouTrack project with all the custom fields

Phase 1 (cloning schema from an existing YT project)
python youtrack_import.py --base https://fabioantonini.youtrack.cloud --token <TOKEN> --clone-from NETKB --short NETKB2 --name "NETKB2 Project" --attach-mode auto --owned-mode simulate --trace-attach --force-text-on-fail


curl.exe -s -H "Authorization: Bearer $TOKEN" ` "$BASE/api/admin/projects?query=NETKB2&fields=id,shortName,name" | jq
[
  {
    "shortName": "NETKB2",
    "name": "NETKB2 Project",
    "id": "0-20",
    "$type": "Project"
  }
]

$YTID="0-20"
curl.exe -s -H "Authorization: Bearer $TOKEN" "$BASE/api/admin/projects/$YTID/customFields?fields=id,%24type,canBeEmpty,field(id,name,fieldType(id)),customField(id,name,fieldType(id)),bundle(id,name)" | jq
[
  {
    "bundle": {
      "name": "Priorities",
      "id": "155-0",
      "$type": "EnumBundle"
    },
    "field": {
      "fieldType": {
        "id": "enum[1]",
        "$type": "FieldType"
      },
      "name": "Priority",
      "id": "153-0",
      "$type": "CustomField"
    },
    "canBeEmpty": false,
    "id": "180-76",
    "$type": "EnumProjectCustomField"
  },
  {
    "bundle": {
      "name": "NETKB2 ProjectStageebd90382-cf8d-40c2-b38b-f5981107f8f4",
      "id": "157-35",
      "$type": "StateBundle"
    },
    "field": {
      "fieldType": {
        "id": "state[1]",
        "$type": "FieldType"
      },
      "name": "Stage",
      "id": "153-12",
      "$type": "CustomField"
    },
    "canBeEmpty": false,
    "id": "180-77",
    "$type": "StateProjectCustomField"
  },
  {
    "bundle": {
      "name": "NETKB2 Project: Assignee",
      "id": "13-20",
      "$type": "UserBundle"
    },
    "field": {
      "fieldType": {
        "id": "user[1]",
        "$type": "FieldType"
      },
      "name": "Assignee",
      "id": "153-3",
      "$type": "CustomField"
    },
    "canBeEmpty": true,
    "id": "181-20",
    "$type": "UserProjectCustomField"
  },
  {
    "field": {
      "fieldType": {
        "id": "string",
        "$type": "FieldType"
      },
      "name": "Categoria (text-fallback)",
      "id": "153-40",
      "$type": "CustomField"
    },
    "canBeEmpty": true,
    "id": "558-8",
    "$type": "SimpleProjectCustomField"
  },
  {
    "field": {
      "fieldType": {
        "id": "string",
        "$type": "FieldType"
      },
      "name": "Protocollo (text-fallback)",
      "id": "153-44",
      "$type": "CustomField"
    },
    "canBeEmpty": true,
    "id": "558-9",
    "$type": "SimpleProjectCustomField"
  },
  {
    "field": {
      "fieldType": {
        "id": "string",
        "$type": "FieldType"
      },
      "name": "Severit?? (text-fallback)",
      "id": "153-47",
      "$type": "CustomField"
    },
    "canBeEmpty": true,
    "id": "558-10",
    "$type": "SimpleProjectCustomField"
  },
  {
    "field": {
      "fieldType": {
        "id": "string",
        "$type": "FieldType"
      },
      "name": "Vendor (text-fallback)",
      "id": "153-50",
      "$type": "CustomField"
    },
    "canBeEmpty": true,
    "id": "558-11",
    "$type": "SimpleProjectCustomField"
  },
  {
    "field": {
      "fieldType": {
        "id": "string",
        "$type": "FieldType"
      },
      "name": "Dispositivo",
      "id": "153-17",
      "$type": "CustomField"
    },
    "canBeEmpty": true,
    "id": "558-12",
    "$type": "SimpleProjectCustomField"
  },
  {
    "field": {
      "fieldType": {
        "id": "string",
        "$type": "FieldType"
      },
      "name": "Versione/OS",
      "id": "153-18",
      "$type": "CustomField"
    },
    "canBeEmpty": true,
    "id": "558-13",
    "$type": "SimpleProjectCustomField"
  }
]
