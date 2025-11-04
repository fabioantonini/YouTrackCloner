# youtrack_import.py
# Requisiti: pip install requests pandas openpyxl
import argparse, time, re, sys
from typing import Dict, List, Optional, Tuple
import pandas as pd
import requests

TRACE_ATTACH = False
OWNED_MODE = "simulate"  # actual | simulate (impostato da CLI)
FORCE_TEXT_ON_FAIL = False
DEFAULT_ENUM_PLACEHOLDER  = "Undefined"
DEFAULT_STATE_PLACEHOLDER = "Not Yet Started"

def _sanitize_vals(vals):
    out, seen = [], set()
    for v in vals or []:
        s = str(v).strip()
        if not s or s in seen:
            continue
        seen.add(s)
        out.append(s)
    return out

# -------------------- HTTP base --------------------
def headers(token: str) -> Dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }

def call(base: str, hdrs: Dict[str,str], method: str, path: str, **kwargs):
    url = f"{base.rstrip('/')}/api{path}"
    r = requests.request(method, url, headers=hdrs, **kwargs)
    if r.status_code >= 300:
        raise SystemExit(f"[HTTP {r.status_code}] {url}\n{r.text}")
    return (r.json() if r.text else None)

# -- Listing paginato con $skip/$top (100) --
def _list_all(base: str, hdrs: Dict[str,str], path_no_api_prefix: str) -> list:
    """
    Esegue GET paginata sul path (già con 'fields=...'), aggiungendo $skip/$top.
    Esempio path: '/admin/customFieldSettings/bundles/enum?fields=id,name'
    """
    items, skip, top = [], 0, 100
    while True:
        sep = "&" if "?" in path_no_api_prefix else "?"
        page = call(base, hdrs, "GET", f"{path_no_api_prefix}{sep}$skip={skip}&$top={top}") or []
        if not page:
            break
        items.extend(page)
        if len(page) < top:
            break
        skip += top
    return items

# -------------------- Progetto --------------------
def get_me(base: str, hdrs: Dict[str,str]):
    return call(base, hdrs, "GET", "/users/me?fields=id,login,name")

def list_projects(base: str, hdrs: Dict[str,str]):
    return call(base, hdrs, "GET", "/admin/projects?fields=id,shortName,name") or []

def get_project_by_short(base: str, hdrs: Dict[str,str], short: str):
    projs = list_projects(base, hdrs)
    return next((p for p in projs if p["shortName"] == short), None)

def create_project(base: str, hdrs: Dict[str,str], name: str, short: str, leader_id: str, dry: bool):
    if dry:
        print(f"[DRY] Creerei progetto {name} ({short}) con leader {leader_id}")
        return {"id": "DRY-PROJ-ID", "name": name, "shortName": short}
    payload = {"name": name, "shortName": short, "leader": {"id": leader_id}}
    return call(base, hdrs, "POST",
                "/admin/projects?template=kanban&fields=id,name,shortName", json=payload)

def fetch_existing_summaries(base: str, hdrs: Dict[str,str], short: str) -> set:
    seen = set()
    skip, top = 0, 100
    while True:
        path = f"/issues?fields=summary&query=project:%20{short}&$skip={skip}&$top={top}"
        items = call(base, hdrs, "GET", path) or []
        if not items:
            break
        for it in items:
            s = it.get("summary")
            if s:
                seen.add(s.strip())
        if len(items) < top:
            break
        skip += top
        time.sleep(0.03)
    return seen

# -------------------- Bundles GLOBALI --------------------
def normalize_bundle_name(project_short: str, field_name: str) -> str:
    base = re.sub(r"\s*\((enum|\[\*\]|state|string)\)\s*$", "", field_name.strip(), flags=re.I)
    return f"{project_short} - {base}"

def ensure_enum_bundle(base: str, hdrs: Dict[str,str], bundle_name: str, values: List[str], dry: bool) -> Dict:
    # lista completa con paginazione
    all_bundles = [] if dry else _list_all(base, hdrs, "/admin/customFieldSettings/bundles/enum?fields=id,name")
    found = None if dry else next((b for b in all_bundles if (b.get("name") == bundle_name)), None)
    if found:
        bundle = found
    else:
        if dry:
            print(f"[DRY] Creerei Enum bundle: {bundle_name} con {len(values)} valori")
            return {"id": "DRY-ENUM-BUNDLE", "name": bundle_name}
        try:
            bundle = call(
                base, hdrs, "POST",
                "/admin/customFieldSettings/bundles/enum?fields=id,name",
                json={"name": bundle_name}
            )
        except SystemExit as e:
            # Se non-unique, rilista e risolvi l'id del bundle esistente
            emsg = str(e).lower()
            if "invalid_properties" in emsg and "not unique" in emsg:
                all_bundles = _list_all(base, hdrs, "/admin/customFieldSettings/bundles/enum?fields=id,name")
                bundle = next((b for b in all_bundles if (b.get("name") == bundle_name)), None)
                if not bundle:
                    raise
            else:
                raise

    if not dry:
        existing_vals = call(
            base, hdrs, "GET",
            f"/admin/customFieldSettings/bundles/enum/{bundle['id']}/values?fields=name,id"
        ) or []
        existing_names = {v["name"] for v in existing_vals}
        for v in values:
            if v not in existing_names:
                call(
                    base, hdrs, "POST",
                    f"/admin/customFieldSettings/bundles/enum/{bundle['id']}/values?fields=name,id",
                    json={"name": v}
                )
    time.sleep(0.5)
    return bundle

def ensure_state_bundle(base: str, hdrs: Dict[str,str], bundle_name: str, states: List[str], dry: bool) -> Dict:
    # lista completa con paginazione
    all_bundles = [] if dry else _list_all(base, hdrs, "/admin/customFieldSettings/bundles/state?fields=id,name")
    found = None if dry else next((b for b in all_bundles if (b.get("name") == bundle_name)), None)
    if found:
        bundle = found
    else:
        if dry:
            print(f"[DRY] Creerei State bundle: {bundle_name} con {len(states)} stati")
            return {"id": "DRY-STATE-BUNDLE", "name": bundle_name}
        try:
            bundle = call(
                base, hdrs, "POST",
                "/admin/customFieldSettings/bundles/state?fields=id,name",
                json={"name": bundle_name}
            )
        except SystemExit as e:
            emsg = str(e).lower()
            if "invalid_properties" in emsg and "not unique" in emsg:
                all_bundles = _list_all(base, hdrs, "/admin/customFieldSettings/bundles/state?fields=id,name")
                bundle = next((b for b in all_bundles if (b.get("name") == bundle_name)), None)
                if not bundle:
                    raise
            else:
                raise

    if not dry:
        existing_vals = call(
            base, hdrs, "GET",
            f"/admin/customFieldSettings/bundles/state/{bundle['id']}/values?fields=id,name,isResolved"
        ) or []
        existing_names = {v["name"] for v in existing_vals}
        for s in states:
            if s not in existing_names:
                call(
                    base, hdrs, "POST",
                    f"/admin/customFieldSettings/bundles/state/{bundle['id']}/values?fields=id,name,isResolved",
                    json={"name": s, "isResolved": False}
                )
    time.sleep(0.5)
    return bundle

# -------------------- Bundles OWNED --------------------
def ensure_owned_bundle(base: str, hdrs: Dict[str,str], name: str) -> dict:
    bundles = call(base, hdrs, "GET",
                   "/admin/customFieldSettings/bundles/ownedField?fields=id,name") or []
    found = next((b for b in bundles if b.get("name") == name), None)
    if found:
        return found
    return call(base, hdrs, "POST",
                "/admin/customFieldSettings/bundles/ownedField?fields=id,name",
                json={"name": name})

def ensure_owned_bundle_values(base: str, hdrs: Dict[str,str], owned_bundle_id: str, values: List[str]):
    existing = call(base, hdrs, "GET",
                    f"/admin/customFieldSettings/bundles/ownedField/{owned_bundle_id}"
                    f"?fields=values(name,id)") or {}
    present = {v["name"] for v in (existing.get("values") or [])}
    for v in values:
        if v not in present:
            call(base, hdrs, "POST",
                 f"/admin/customFieldSettings/bundles/ownedField/{owned_bundle_id}/values?fields=id,name",
                 json={"name": v})

# -------------------- Prototipi Custom Field --------------------
# fieldType.id canonici: "string", "enum[1]", "enum[*]" (se abiliti multi), "state[1]"
def ensure_text_cf(base: str, hdrs: Dict[str,str], field_name: str, dry: bool) -> Dict:
    cfs = [] if dry else call(base, hdrs, "GET",
                              "/admin/customFieldSettings/customFields?fields=id,name,fieldType(id)")
    found = None if dry else next((f for f in cfs if f["name"] == field_name), None)
    if found:
        return found
    if dry:
        print(f"[DRY] Creerei CustomField (string): {field_name}")
        return {"id": "DRY-TXT-CF", "name": field_name}
    body = {"name": field_name, "fieldType": {"id": "string"}}
    return call(base, hdrs, "POST",
                "/admin/customFieldSettings/customFields?fields=id,name,fieldType(id)",
                json=body)

def ensure_enum_cf(base: str, hdrs: Dict[str,str], field_name: str, dry: bool) -> Dict:
    cfs = [] if dry else call(base, hdrs, "GET",
                              "/admin/customFieldSettings/customFields?fields=id,name,fieldType(id)")
    found = None if dry else next((f for f in cfs if f["name"] == field_name), None)
    if found:
        return found
    if dry:
        print(f"[DRY] Creerei CustomField (enum[1]): {field_name}")
        return {"id": "DRY-ENUM-CF", "name": field_name}
    body = {"name": field_name, "fieldType": {"id": "enum[1]"}}
    return call(base, hdrs, "POST",
                "/admin/customFieldSettings/customFields?fields=id,name,fieldType(id)",
                json=body)

def ensure_state_cf(base: str, hdrs: Dict[str,str], field_name: str, dry: bool) -> Dict:
    cfs = [] if dry else call(base, hdrs, "GET",
                              "/admin/customFieldSettings/customFields?fields=id,name,fieldType(id)")
    found = None if dry else next((f for f in cfs if f["name"] == field_name), None)
    if found:
        return found
    if dry:
        print(f"[DRY] Creerei CustomField (state[1]): {field_name}")
        return {"id": "DRY-STATE-CF", "name": field_name}
    body = {"name": field_name, "fieldType": {"id": "state[1]"}}
    return call(base, hdrs, "POST",
                "/admin/customFieldSettings/customFields?fields=id,name,fieldType(id)",
                json=body)

# -------------------- Attach CF al progetto --------------------
def _trace(label: str, body: dict, pcf_type: str):
    if TRACE_ATTACH:
        print(f"[TRACE-ATTACH] {label} pcf_type={pcf_type} body={body}")

def ensure_field_attached_to_project(base: str, hdrs: Dict[str,str], project_id: str,
                                     cf_id: str, kind_hint: str, bundle_id: Optional[str],
                                     can_be_empty: bool = True, dry: bool = False,
                                     attach_mode: str = "auto",
                                     enum_values_for_owned: Optional[List[str]] = None,
                                     state_values_for_owned: Optional[List[str]] = None):
    """
    Attacca 'cf_id' al progetto in modo robusto:
      - auto: prova PRIMA bundle GLOBALI (customField → field → minimal), POI fallback ytfix → ytfix-uuid, infine owned.
      - owned: crea Owned*Bundle (o simulato) + valori, poi attach.
    """
    if dry:
        print(f"[DRY] Attach CF {cf_id} → project {project_id} (mode={attach_mode}, bundle={bundle_id or '-'})")
        return

    # già attaccato?
    attached = call(base, hdrs, "GET",
                    f"/admin/projects/{project_id}/customFields?fields=field(id),customField(id),$type") or []
    if any(((it.get("field") or {}).get("id") == cf_id) or ((it.get("customField") or {}).get("id") == cf_id)
           for it in attached):
        return

    # prototipo → fieldType.id
    proto = call(base, hdrs, "GET",
                 f"/admin/customFieldSettings/customFields/{cf_id}?fields=id,name,fieldType(id)") or {}
    ftype = (proto.get("fieldType") or {}).get("id", "").lower().strip()
    if not ftype:
        raise SystemExit(f"[FATAL] Prototipo CF {cf_id} senza fieldType.id")

    # mapping
    if ftype == "string":
        pcf_type = "SimpleProjectCustomField"; needs_bundle = False; bundle_class = None
    elif ftype == "enum[1]":
        pcf_type = "SingleEnumProjectCustomField"; needs_bundle = True; bundle_class = ("EnumBundle", "OwnedEnumBundle")
    elif ftype == "enum[*]":
        pcf_type = "MultipleEnumProjectCustomField"; needs_bundle = True; bundle_class = ("EnumBundle", "OwnedEnumBundle")
    elif ftype == "state[1]":
        pcf_type = "StateProjectCustomField"; needs_bundle = True; bundle_class = ("StateBundle", "OwnedStateBundle")
    else:
        if kind_hint == "string":
            pcf_type = "SimpleProjectCustomField"; needs_bundle = False; bundle_class = None
        elif kind_hint == "state":
            pcf_type = "StateProjectCustomField"; needs_bundle = True; bundle_class = ("StateBundle", "OwnedStateBundle")
        else:
            pcf_type = "SingleEnumProjectCustomField"; needs_bundle = True; bundle_class = ("EnumBundle", "OwnedEnumBundle")

    # --- SINGLE cleanup ghost PCF (by id o by name) ---
    try:
        attached_list = call(
            base, hdrs, "GET",
            f"/admin/projects/{project_id}/customFields?fields=id,field(id,name),customField(id,name)"
        ) or []
        proto_name = proto.get("name")
        for it in attached_list:
            pcf_id = it.get("id")
            fobj   = it.get("field") or {}
            cfobj  = it.get("customField") or {}
            same_id   = (fobj.get("id") == cf_id) or (cfobj.get("id") == cf_id)
            same_name = (fobj.get("name") == proto_name) or (cfobj.get("name") == proto_name)
            if pcf_id and (same_id or same_name):
                try:
                    call(base, hdrs, "DELETE", f"/admin/projects/{project_id}/customFields/{pcf_id}")
                except SystemExit:
                    pass
        time.sleep(0.2)
    except SystemExit:
        # se fallisce la cleanup, prosegui comunque
        pass

    # === GLOBALI: customField → field ===
    if attach_mode in ("auto", "customField"):
        try:
            bodyA = {"$type": pcf_type,
                     "customField": {"id": cf_id},
                     "canBeEmpty": can_be_empty}
            if needs_bundle:
                if not bundle_id:
                    raise SystemExit(f"[FATAL] CF '{proto.get('name')}' ({ftype}) richiede bundle_id.")
                bundle_check_path = "/admin/customFieldSettings/bundles/enum" if "Enum" in (bundle_class or ("", ""))[0] else "/admin/customFieldSettings/bundles/state"
                call(base, hdrs, "GET", f"{bundle_check_path}/{bundle_id}?fields=id")
                bodyA["bundle"] = {"id": bundle_id}
            _trace("customField →", bodyA, pcf_type)
            call(base, hdrs, "POST", f"/admin/projects/{project_id}/customFields", json=bodyA)
            return
        except SystemExit:
            if attach_mode == "customField":
                print("\n[ATTACH-ERROR] modalità customField fallita.")
                raise

    if attach_mode in ("auto", "field"):
        try:
            bodyB = {"$type": pcf_type,
                     "field": {"id": cf_id},
                     "canBeEmpty": can_be_empty}
            if needs_bundle:
                if not bundle_id:
                    raise SystemExit(f"[FATAL] CF '{proto.get('name')}' ({ftype}) richiede bundle_id.")
                bundle_check_path = "/admin/customFieldSettings/bundles/enum" if "Enum" in (bundle_class or ("", ""))[0] else "/admin/customFieldSettings/bundles/state"
                call(base, hdrs, "GET", f"{bundle_check_path}/{bundle_id}?fields=id")
                bodyB["bundle"] = {"id": bundle_id}
            _trace("field →", bodyB, pcf_type)
            call(base, hdrs, "POST", f"/admin/projects/{project_id}/customFields", json=bodyB)
            return
        except SystemExit:
            if attach_mode == "field":
                print("\n[ATTACH-ERROR] modalità field fallita.")
                raise

    # === Minimal attempt: niente $type top-level ===
    if attach_mode == "auto":
        try:
            body_min = {"canBeEmpty": can_be_empty}
            if needs_bundle:
                if not bundle_id:
                    raise SystemExit(f"[FATAL] CF '{proto.get('name')}' ({ftype}) richiede bundle_id.")
                body_min["bundle"] = {"id": bundle_id}
            body_min["customField"] = {"id": cf_id}
            _trace("minimal →", body_min, "(no $type)")
            call(base, hdrs, "POST", f"/admin/projects/{project_id}/customFields", json=body_min)
            return
        except SystemExit:
            # 1º fallback: ytfix (CF/bundle sanificati riusabili)
            ok = attach_with_ytfix(
                base, hdrs, project_id,
                proto.get("name") or cf_id, ftype, can_be_empty,
                enum_values_for_owned, state_values_for_owned
            )
            if ok:
                return
            # 2º fallback: ytfix-uuid (CF/bundle completamente nuovi e unici)
            ok2 = attach_with_ytfix_uuid(
                base, hdrs, project_id,
                proto.get("name") or cf_id, ftype, can_be_empty,
                enum_values_for_owned, state_values_for_owned
            )
            if ok2:
                return

    # === OWNED: actual o simulate ===
    if attach_mode in ("auto", "owned"):
        try:
            owned_name_actual = f"{project_id} - {(proto.get('name') or cf_id)} (owned)"
            owned_name_sim    = f"{project_id} - {(proto.get('name') or cf_id)} (owned-sim)"
            mode = OWNED_MODE

            if pcf_type in ("SingleEnumProjectCustomField", "MultipleEnumProjectCustomField"):
                values = enum_values_for_owned or [DEFAULT_ENUM_PLACEHOLDER]
                if mode == "simulate":
                    gb = ensure_enum_bundle(base, hdrs, owned_name_sim, values, dry=False)
                    body_owned = {"$type": pcf_type, "field": {"id": cf_id}, "canBeEmpty": can_be_empty,
                                "bundle": {"id": gb["id"]}}
                else:
                    ob = ensure_owned_bundle(base, hdrs, owned_name_actual)
                    ensure_owned_bundle_values(base, hdrs, ob["id"], values)
                    body_owned = {"$type": pcf_type, "field": {"id": cf_id}, "canBeEmpty": can_be_empty,
                                "bundle": {"id": ob["id"]}}
                _trace("owned(sim) attach →" if mode == "simulate" else "owned(actual) attach →", body_owned, pcf_type)
                call(base, hdrs, "POST", f"/admin/projects/{project_id}/customFields", json=body_owned)
                return

            if pcf_type == "StateProjectCustomField":
                states = state_values_for_owned or [DEFAULT_STATE_PLACEHOLDER]
                if mode == "simulate":
                    gb = ensure_state_bundle(base, hdrs, owned_name_sim, states, dry=False)
                    body_owned = {"$type": pcf_type, "field": {"id": cf_id}, "canBeEmpty": can_be_empty,
                                "bundle": {"id": gb["id"]}}
                else:
                    ob = ensure_owned_bundle(base, hdrs, owned_name_actual)
                    ensure_owned_bundle_values(base, hdrs, ob["id"], states)
                    body_owned = {"$type": pcf_type, "field": {"id": cf_id}, "canBeEmpty": can_be_empty,
                                "bundle": {"id": ob["id"]}}
                _trace("owned(sim) attach →" if mode == "simulate" else "owned(actual) attach →", body_owned, pcf_type)
                call(base, hdrs, "POST", f"/admin/projects/{project_id}/customFields", json=body_owned)
                return

            # string: semplice
            body_owned_simple = {"$type": pcf_type, "field": {"id": cf_id}, "canBeEmpty": can_be_empty}
            _trace("owned(simple) →", body_owned_simple, pcf_type)
            call(base, hdrs, "POST", f"/admin/projects/{project_id}/customFields", json=body_owned_simple)
            return

        except SystemExit:
            # NON faccio raise: lascio proseguire al fallback finale (text-fallback) se richiesto
            pass

    # === ULTIMO FALLBACK: forza testo se richiesto e se non è già string ===
    if (globals().get("FORCE_TEXT_ON_FAIL") or False) and pcf_type != "SimpleProjectCustomField":
        text_name = f"{(proto.get('name') or cf_id)} (text-fallback)"

        # risolvi/crea prototipo di testo
        cfs_all = call(base, hdrs, "GET",
                       "/admin/customFieldSettings/customFields?fields=id,name,fieldType(id)") or []
        by_name = next((c for c in cfs_all if c.get("name") == text_name), None)
        if not by_name:
            created = ensure_text_cf(base, hdrs, text_name, dry=False)
            text_cf_id = created["id"]
        else:
            text_cf_id = by_name["id"]

        # 1) forma "ufficiale": $type + field
        body_text1 = {
            "$type": "SimpleProjectCustomField",
            "field": {"id": text_cf_id},
            "canBeEmpty": can_be_empty
        }
        _trace("text-fallback (field+$type) →", body_text1, "SimpleProjectCustomField")
        try:
            call(base, hdrs, "POST", f"/admin/projects/{project_id}/customFields", json=body_text1)
            return
        except SystemExit:
            pass

        # 2) minimal: niente $type, usa 'field'
        body_text2 = {
            "field": {"id": text_cf_id},
            "canBeEmpty": can_be_empty
        }
        _trace("text-fallback (field minimal) →", body_text2, "(no $type)")
        try:
            call(base, hdrs, "POST", f"/admin/projects/{project_id}/customFields", json=body_text2)
            return
        except SystemExit:
            pass

        # 3) (opzionale) tentativo con 'customField' se l'istanza lo accetta
        body_text3 = {
            "$type": "SimpleProjectCustomField",
            "customField": {"id": text_cf_id},
            "canBeEmpty": can_be_empty
        }
        _trace("text-fallback (customField+$type) →", body_text3, "SimpleProjectCustomField")
        call(base, hdrs, "POST", f"/admin/projects/{project_id}/customFields", json=body_text3)
        return


    # Se siamo qui, non è rimasto altro da provare
    raise SystemExit(f"[FATAL] Attach fallito per CF {proto.get('name') or cf_id} ({ftype}) in ogni modalità.")

def attach_with_ytfix(base, hdrs, project_id, proto_name, ftype, can_be_empty, enum_vals=None, state_vals=None):
    """
    Fallback robusto: crea un CF nuovo e un bundle nuovo 'ytfix' con valori sanificati,
    poi attach minimal. Ritorna True se va a buon fine, False se fallisce.
    """
    import time
    safe_name = f"{proto_name} (ytfix)"
    cfs = call(base, hdrs, "GET", "/admin/customFieldSettings/customFields?fields=id,name,fieldType(id)") or []
    found = next((c for c in cfs if c["name"] == safe_name), None)
    if not found:
        if ftype == "string":
            created = ensure_text_cf(base, hdrs, safe_name, False)
        elif ftype.startswith("enum"):
            created = ensure_enum_cf(base, hdrs, safe_name, False)
        elif ftype.startswith("state"):
            created = ensure_state_cf(base, hdrs, safe_name, False)
        else:
            return False
        cf_safe_id = created["id"]
    else:
        cf_safe_id = found["id"]

    # bundle “ytfix”
    gb = None
    if ftype.startswith("enum"):
        vals = _sanitize_vals(enum_vals) or [DEFAULT_ENUM_PLACEHOLDER]
        bname = f"{project_id} - {safe_name} (bundle-ytfix)"
        gb = ensure_enum_bundle(base, hdrs, bname, vals, dry=False)
    elif ftype.startswith("state"):
        vals = _sanitize_vals(state_vals) or [DEFAULT_STATE_PLACEHOLDER]
        bname = f"{project_id} - {safe_name} (bundle-ytfix)"
        gb = ensure_state_bundle(base, hdrs, bname, vals, dry=False)

    if gb:
        if ftype.startswith("enum"):
            _ = call(base, hdrs, "GET", f"/admin/customFieldSettings/bundles/enum/{gb['id']}?fields=id")
        else:
            _ = call(base, hdrs, "GET", f"/admin/customFieldSettings/bundles/state/{gb['id']}?fields=id")
        time.sleep(0.2)

    # attach MINIMAL
    body_min = {"canBeEmpty": can_be_empty, "customField": {"id": cf_safe_id}}
    if gb:
        body_min["bundle"] = {"id": gb["id"]}
    _trace("ytfix minimal →", body_min, "(no $type)")

    try:
        call(base, hdrs, "POST", f"/admin/projects/{project_id}/customFields", json=body_min)
        return True
    except SystemExit:
        return False
import uuid

def attach_with_ytfix_uuid(base, hdrs, project_id, proto_name, ftype, can_be_empty, enum_vals=None, state_vals=None):
    """
    Fallback finale: crea un CF nuovo con nome unico e un bundle nuovo con nome unico,
    poi prova l'attach 'minimal'. Ritorna True se va, False altrimenti.
    """
    unique = uuid.uuid4().hex[:8]
    safe_name = f"{proto_name} (ytfix-{unique})"

    # 1) Crea prototipo CF "unico"
    if ftype == "string":
        created = ensure_text_cf(base, hdrs, safe_name, False)
    elif ftype.startswith("enum"):
        created = ensure_enum_cf(base, hdrs, safe_name, False)
    elif ftype.startswith("state"):
        created = ensure_state_cf(base, hdrs, safe_name, False)
    else:
        return False
    cf_safe_id = created["id"]

    # 2) Crea bundle "unico"
    gb = None
    if ftype.startswith("enum"):
        vals = _sanitize_vals(enum_vals) or [DEFAULT_ENUM_PLACEHOLDER]
        bname = f"{project_id} - {safe_name} (bundle)"
        gb = ensure_enum_bundle(base, hdrs, bname, vals, dry=False)
    elif ftype.startswith("state"):
        vals = _sanitize_vals(state_vals) or [DEFAULT_STATE_PLACEHOLDER]
        bname = f"{project_id} - {safe_name} (bundle)"
        gb = ensure_state_bundle(base, hdrs, bname, vals, dry=False)

    # 3) Warm-up + attach minimal
    import time
    if gb:
        if ftype.startswith("enum"):
            _ = call(base, hdrs, "GET", f"/admin/customFieldSettings/bundles/enum/{gb['id']}?fields=id")
        else:
            _ = call(base, hdrs, "GET", f"/admin/customFieldSettings/bundles/state/{gb['id']}?fields=id")
        time.sleep(0.2)

    body_min = {"canBeEmpty": can_be_empty, "customField": {"id": cf_safe_id}}
    if gb:
        body_min["bundle"] = {"id": gb["id"]}
    _trace("ytfix-uuid minimal →", body_min, "(no $type)")
    try:
        call(base, hdrs, "POST", f"/admin/projects/{project_id}/customFields", json=body_min)
        return True
    except SystemExit:
        return False

# -------------------- Clone schema da progetto sorgente --------------------
def fetch_project_fields(base, hdrs, project_id):
    return call(base, hdrs, "GET",
        f"/admin/projects/{project_id}/customFields?"
        "fields=$type,canBeEmpty,"
        "field(id,name,fieldType(id)),"
        "bundle($type,id,name,values(id,name,isResolved))") or []

def find_project_by_short(base, hdrs, short):
    return get_project_by_short(base, hdrs, short)

def clone_schema_from_project(base, hdrs, src_short, dst_project_id, owned_mode: str, dry=False):
    src = find_project_by_short(base, hdrs, src_short)
    if not src:
        raise SystemExit(f"[FATAL] Progetto sorgente '{src_short}' non trovato")

    pfields = fetch_project_fields(base, hdrs, src["id"]) or []

    def _resolve_or_create_cf(fname: str, ftype: str) -> str:
        """Risolvi CF per NOME nel target; se manca crealo e ritorna SEMPRE l'id del target."""
        cfs = call(base, hdrs, "GET", "/admin/customFieldSettings/customFields?fields=id,name,fieldType(id)") or []
        by_name = next((c for c in cfs if c["name"] == fname), None)
        if by_name:
            return by_name["id"]
        # crea nuovo prototipo coerente con ftype
        if dry:
            print(f"[DRY][CLONE] Creerei prototipo CF '{fname}' ({ftype})")
            return "DRY-CF-ID"
        if ftype == "string":
            created = ensure_text_cf(base, hdrs, fname, False)
        elif ftype.startswith("enum"):
            created = ensure_enum_cf(base, hdrs, fname, False)
        elif ftype.startswith("state"):
            created = ensure_state_cf(base, hdrs, fname, False)
        else:
            raise SystemExit(f"[FATAL] fieldType non supportato: {ftype}")
        return created["id"]

    for pf in pfields:
        f = pf.get("field") or {}
        fname = f.get("name")
        ftype = ((f.get("fieldType") or {}).get("id") or "").lower()
        if not fname:
            continue

        # 1) Risolvi/crea il prototipo CF nel TARGET per NOME
        fid = _resolve_or_create_cf(fname, ftype)

        needs_bundle = ftype in ("enum[1]", "enum[*]", "state[1]")
        can_be_empty = pf.get("canBeEmpty", True)
        bundle = pf.get("bundle")

        # Prepara valori
        enum_vals, state_vals = [], []
        if needs_bundle:
            src_values = [v["name"] for v in ((bundle or {}).get("values") or [])]
            if ftype.startswith("enum"):
                enum_vals = _sanitize_vals(src_values) or [DEFAULT_ENUM_PLACEHOLDER]
            else:
                state_vals = _sanitize_vals(src_values) or [DEFAULT_STATE_PLACEHOLDER]
            btype = (bundle or {}).get("$type", "")

            # 2) Crea SEMPRE un bundle nuovo nel TARGET (namespaced)
            if btype.startswith("Owned"):
                ns_name = f"{dst_project_id} - {fname} (owned-sim)" if owned_mode == "simulate" else f"{dst_project_id} - {fname} (owned)"
                if owned_mode == "simulate":
                    gb = ensure_state_bundle(base, hdrs, ns_name, state_vals, dry) if ftype.startswith("state") \
                         else ensure_enum_bundle(base, hdrs, ns_name, enum_vals, dry)
                    bundle_id = gb["id"]
                else:
                    # owned "actual": il bundle lo creerà ensure_field_attached_to_project
                    bundle_id = None
            else:
                clone_bname = f"{dst_project_id} - {fname} (clone)"
                gb = ensure_state_bundle(base, hdrs, clone_bname, state_vals, dry) if ftype.startswith("state") \
                     else ensure_enum_bundle(base, hdrs, clone_bname, enum_vals, dry)
                bundle_id = gb["id"]
        else:
            bundle_id = None

        if TRACE_ATTACH:
            info_vals = enum_vals if enum_vals else state_vals
            print(f"[CLONE] Attaching field '{fname}' (cf_id={fid}, type={ftype}) "
                  f"to project {dst_project_id} using bundle_id={bundle_id or '-'} "
                  f"(owned_mode={owned_mode}, values={len(info_vals)})")

        import time
        if bundle_id:
            if ftype.startswith("enum"):
                _ = call(base, hdrs, "GET", f"/admin/customFieldSettings/bundles/enum/{bundle_id}?fields=id")
            else:
                _ = call(base, hdrs, "GET", f"/admin/customFieldSettings/bundles/state/{bundle_id}?fields=id")
            time.sleep(0.2)

        # 3) Attach robusto (customField → field → owned(sim/actual)), con fallback CF "(clone)" se 400
        try:
            ensure_field_attached_to_project(
                base, hdrs, dst_project_id, fid,
                kind_hint=("state" if ftype.startswith("state") else ("enum" if ftype.startswith("enum") else "string")),
                bundle_id=bundle_id,
                can_be_empty=can_be_empty,
                dry=dry,
                attach_mode="auto",
                enum_values_for_owned=(enum_vals or None),
                state_values_for_owned=(state_vals or None)
            )
        except SystemExit as e:
            msg = str(e)
            if "HTTP 400" in msg and "DatabaseEntity" in msg:
                # fallback: crea un prototipo CF "pulito" con suffix (clone) e riprova
                clone_fname = f"{fname} (clone)"
                new_fid = _resolve_or_create_cf(clone_fname, ftype)
                print(f"[CLONE][FALLBACK] Attach con CF rinominato: '{clone_fname}' id={new_fid}")
                ensure_field_attached_to_project(
                    base, hdrs, dst_project_id, new_fid,
                    kind_hint=("state" if ftype.startswith("state") else ("enum" if ftype.startswith("enum") else "string")),
                    bundle_id=bundle_id,
                    can_be_empty=can_be_empty,
                    dry=dry,
                    attach_mode="auto",
                    enum_values_for_owned=(enum_vals or None),
                    state_values_for_owned=(state_vals or None)
                )
            else:
                raise

# -------------------- Issues & Link --------------------
def create_issue(base: str, hdrs: Dict[str,str], project_id: str,
                 summary: str, description: str, custom_fields_payload: List[Dict],
                 dry: bool) -> Dict:
    if dry:
        print(f"[DRY] Creerei issue: {summary}")
        return {"id": f"DRY-{abs(hash(summary))%65535}", "idReadable": "PRJ-XXX"}
    body = {
        "project": {"id": project_id},
        "summary": summary,
        "description": description or "",
        "customFields": custom_fields_payload
    }
    return call(base, hdrs, "POST", "/issues?fields=id,idReadable", json=body)

def get_subtask_inward_linktype(base: str, hdrs: Dict[str,str]) -> str:
    items = call(base, hdrs, "GET", "/issueLinkTypes?fields=id,name,directed,sourceToTarget,targetToSource")
    for lt in items:
        if str(lt.get("name","")).lower().startswith("subtask"):
            return f"{lt['id']}t"  # inward ("subtask of")
    raise SystemExit("Link type 'Subtask' non trovato")

def link_subtask_of(base: str, hdrs: Dict[str,str], child_id: str, parent_id: str,
                    inward_linktype_id: str, dry: bool):
    if dry:
        print(f"[DRY] Link: {child_id} --subtask of--> {parent_id}")
        return
    call(base, hdrs, "POST",
         f"/issues/{child_id}/links/{inward_linktype_id}/issues",
         params={"fields":"id,idReadable"},
         json={"id": parent_id})

# -------------------- Excel parsing --------------------
def parse_excel(path: str):
    df = pd.read_excel(path, sheet_name="FINAL")
    base_cols = ["$type$", "ID", "Summary"]
    custom_cols = [c for c in df.columns if c not in base_cols]

    enum_cols   = [c for c in custom_cols if re.search(r"\(enum\)\s*$", c, flags=re.I)]
    state_cols  = [c for c in custom_cols if re.search(r"\(state\)\s*$", c, flags=re.I)]
    string_cols = [c for c in custom_cols if re.search(r"\(string\)\s*$", c, flags=re.I)]

    def uniq_list(col):
        vals = [v for v in df[col].dropna().tolist()]
        seen, out = set(), []
        for v in vals:
            sv = str(v).strip()
            if sv and sv not in seen:
                seen.add(sv); out.append(sv)
        return out

    enum_values  = {c: uniq_list(c) for c in enum_cols}
    state_values = {c: uniq_list(c) for c in state_cols}

    issues, links = [], []
    current_issue_excel_id: Optional[int] = None
    for _, row in df.iterrows():
        t = str(row.get("$type$", "")).strip().lower()
        if t == "issue":
            current_issue_excel_id = int(row["ID"])
            issue = {
                "excel_id": current_issue_excel_id,
                "summary": str(row.get("Summary") or "").strip(),
                "fields": {c: (None if pd.isna(row.get(c)) else str(row.get(c)).strip()) for c in custom_cols}
            }
            issues.append(issue)
        elif t == "link":
            if current_issue_excel_id is None:
                raise SystemExit("Riga 'link' senza issue precedente.")
            relation = str(row.get("Summary") or "").strip().lower()
            if relation == "subtask of":
                parent_excel_id = int(row["ID"])
                links.append((current_issue_excel_id, parent_excel_id))
        else:
            pass

    return {
        "issues": issues,
        "links": links,
        "enum_cols": enum_cols,
        "state_cols": state_cols,
        "string_cols": string_cols,
        "enum_values": enum_values,
        "state_values": state_values
    }

# -------------------- Helpers Fase 2 (validazione valori ammessi) --------------------
def get_project_attached_fields(base: str, hdrs: Dict[str,str], project_id: str):
    # ritorna lista di PCF con mapping fieldId -> (pcf_type, bundle_id, bundle_type, allowed_values_by_name)
    pfs = call(base, hdrs, "GET",
        f"/admin/projects/{project_id}/customFields?"
        "fields=$type,canBeEmpty,"
        "field(id,name,fieldType(id)),"
        "bundle($type,id,name,values(id,name,isResolved))") or []
    by_name = {}
    for pf in pfs:
        field = pf.get("field") or {}
        name  = field.get("name")
        ftype = ((field.get("fieldType") or {}).get("id") or "").lower()
        b     = pf.get("bundle")
        allowed = {}
        if b:
            for v in (b.get("values") or []):
                allowed[v["name"]] = v["id"]
        by_name[name] = {
            "pcf_type": pf.get("$type",""),
            "fieldTypeId": ftype,
            "bundle_id": (b or {}).get("id"),
            "bundle_type": (b or {}).get("$type"),
            "allowed": allowed
        }
    return by_name

def ensure_value_in_bundle(base: str, hdrs: Dict[str,str], bundle_id: str, bundle_type: str, value_name: str):
    # bundle_type: EnumBundle | StateBundle | OwnedEnumBundle | OwnedStateBundle
    if "Enum" in bundle_type:
        path = f"/admin/customFieldSettings/bundles/enum/{bundle_id}/values?fields=id,name"
        call(base, hdrs, "POST", path, json={"name": value_name})
    elif "State" in bundle_type:
        path = f"/admin/customFieldSettings/bundles/state/{bundle_id}/values?fields=id,name,isResolved"
        call(base, hdrs, "POST", path, json={"name": value_name, "isResolved": False})
    else:
        raise SystemExit(f"[FATAL] bundle_type sconosciuto: {bundle_type}")

# -------------------- Main --------------------
def main():
    global TRACE_ATTACH, OWNED_MODE
    ap = argparse.ArgumentParser(description="Clona schema progetto YouTrack e/o importa da Excel con gerarchie 'subtask of'")
    ap.add_argument("--file", help="Documento Excel .xlsx con righe issue/link (Fase 2)")
    ap.add_argument("--base", required=True)
    ap.add_argument("--token", required=True)
    ap.add_argument("--short", required=True, help="Project short name (es. NETKB) per il progetto target")
    ap.add_argument("--name", help="Project name esteso per il progetto target (richiesto se va creato)")
    ap.add_argument("--prefix", default="", help="Prefisso da anteporre al Summary es. [NETKB]")
    ap.add_argument("--idempotent", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--trace-attach", action="store_true", help="Diagnostica durante attach CF")
    ap.add_argument("--attach-mode", choices=["auto","owned","customField","field"], default="auto",
                    help="Strategia attach CF: auto (globali→owned), owned, customField, field")
    ap.add_argument("--force-text-on-fail", action="store_true",
                    help="Se l'attach di enum/state continua a fallire, crea un CF di testo '<Nome> (text-fallback)' e lo attacca."
    )

    # Fase 1 (clone schema)
    ap.add_argument("--clone-from", help="Short name del progetto sorgente/template da cui clonare lo schema (Fase 1)")
    ap.add_argument("--owned-mode", choices=["actual","simulate"], default="simulate",
                    help="Gestione campi owned in clone/attach owned: actual usa Owned*Bundle, simulate usa bundle globali namespaced")
    # Fase 2 (extend bundles)
    ap.add_argument("--extend-bundles", choices=["none","global","owned"], default="none",
                    help="Se Excel contiene valori non ammessi: none=errore, global/owned=estendi bundle relativo")
    args = ap.parse_args()
    global TRACE_ATTACH, OWNED_MODE, FORCE_TEXT_ON_FAIL
    TRACE_ATTACH = bool(args.trace_attach)
    OWNED_MODE = args.owned_mode
    FORCE_TEXT_ON_FAIL = bool(args.force_text_on_fail)

    hdrs = headers(args.token)
    me = get_me(args.base, hdrs)

    # Progetto target
    proj = get_project_by_short(args.base, hdrs, args.short)
    if proj:
        if "pending deletion" in proj["name"].lower():
            raise SystemExit(
                f"[FATAL] Il progetto {proj['shortName']} ({proj['id']}) è in stato 'pending deletion'. "
                "Scegli uno short diverso oppure attendi la cancellazione completa."
            )
        print(f"[INFO] Progetto esistente: {proj['name']} ({proj['shortName']}) id={proj['id']}")
    else:
        if not args.name:
            raise SystemExit("[FATAL] --name è richiesto per creare il progetto target")
        proj = create_project(args.base, hdrs, args.name, args.short, me["id"], dry=args.dry_run)
        print(f"[INFO] Creato progetto: {proj['name']} ({proj['shortName']}) id={proj['id']}")

    # Fase 1: clone schema (opzionale)
    if args.clone_from:
        print(f"[INFO] Clono schema da '{args.clone_from}' → progetto {proj['shortName']} ({proj['id']}) [owned-mode={args.owned_mode}]")
        clone_schema_from_project(args.base, hdrs, args.clone_from, proj["id"], args.owned_mode, dry=args.dry_run)

    # Se non c'è file Excel, termina qui (solo clone schema)
    if not args.file:
        print("[DONE] Schema pronto. Nessun Excel da importare (Fase 2 non eseguita).")
        return

    # Fase 2: import Excel
    parsed = parse_excel(args.file)
    print(f"[INFO] Excel: {len(parsed['issues'])} issues, {len(parsed['links'])} link; "
          f"{len(parsed['enum_cols'])} enum, {len(parsed['state_cols'])} state, {len(parsed['string_cols'])} string")

    # 1) Prepara bundles/CF dai titoli Excel (solo se non già clonati)
    cf_name_to_type: Dict[str,str] = {}
    cf_name_to_kind: Dict[str,str] = {}
    cf_name_to_bundle_id: Dict[str,Optional[str]] = {}

    # ENUM
    for col in parsed["enum_cols"]:
        enum_vals = parsed["enum_values"][col]
        if not enum_vals:
            print(f"[WARN] La colonna enum '{col}' non ha valori in Excel: inietto '{DEFAULT_ENUM_PLACEHOLDER}'.")
            enum_vals = [DEFAULT_ENUM_PLACEHOLDER]
        bundle_name = normalize_bundle_name(args.short, col)
        bundle = ensure_enum_bundle(args.base, hdrs, bundle_name,
                                    enum_vals if args.attach_mode != "owned" or OWNED_MODE == "simulate" else [],
                                    args.dry_run)
        cf = ensure_enum_cf(args.base, hdrs, col, args.dry_run)
        ensure_field_attached_to_project(args.base, hdrs, proj["id"], cf["id"],
                                         kind_hint="enum",
                                         bundle_id=bundle["id"],
                                         can_be_empty=True, dry=args.dry_run,
                                         attach_mode=args.attach_mode,
                                         enum_values_for_owned=enum_vals)
        cf_name_to_type[col] = "SingleEnumIssueCustomField"
        cf_name_to_kind[col] = "enum"
        cf_name_to_bundle_id[col] = bundle["id"]

    # STATE
    for col in parsed["state_cols"]:
        state_vals = parsed["state_values"][col]
        if not state_vals:
            print(f"[WARN] La colonna state '{col}' non ha stati in Excel: inietto '{DEFAULT_STATE_PLACEHOLDER}'.")
            state_vals = [DEFAULT_STATE_PLACEHOLDER]
        bundle_name = normalize_bundle_name(args.short, col)
        bundle = ensure_state_bundle(args.base, hdrs, bundle_name,
                                     state_vals if args.attach_mode != "owned" or OWNED_MODE == "simulate" else [],
                                     args.dry_run)
        cf = ensure_state_cf(args.base, hdrs, col, args.dry_run)
        ensure_field_attached_to_project(args.base, hdrs, proj["id"], cf["id"],
                                         kind_hint="state",
                                         bundle_id=bundle["id"],
                                         can_be_empty=True, dry=args.dry_run,
                                         attach_mode=args.attach_mode,
                                         state_values_for_owned=state_vals)
        cf_name_to_type[col] = "StateIssueCustomField"
        cf_name_to_kind[col] = "state"
        cf_name_to_bundle_id[col] = bundle["id"]

    # STRING
    for col in parsed["string_cols"]:
        cf = ensure_text_cf(args.base, hdrs, col, args.dry_run)
        ensure_field_attached_to_project(args.base, hdrs, proj["id"], cf["id"],
                                         kind_hint="string",
                                         bundle_id=None,
                                         can_be_empty=True, dry=args.dry_run,
                                         attach_mode=args.attach_mode)
        cf_name_to_type[col] = "SimpleIssueCustomField"
        cf_name_to_kind[col] = "string"
        cf_name_to_bundle_id[col] = None

    # 2) Validazione schema attaccato e (opzionale) estensione bundles
    attached = get_project_attached_fields(args.base, hdrs, proj["id"])
    def ensure_allowed_or_extend(col: str, value: str):
        meta = attached.get(col)
        if not meta:
            raise SystemExit(f"[FATAL] Campo '{col}' non attaccato al progetto target.")
        if meta["fieldTypeId"] not in ("enum[1]","enum[*]","state[1]"):
            return  # nothing to check
        if value in meta["allowed"]:
            return
        if args.extend_bundles == "none":
            raise SystemExit(f"[FATAL] Valore '{value}' non ammesso per '{col}'. Usa --extend-bundles.")
        # Estendi bundle
        if not meta["bundle_id"] or not meta["bundle_type"]:
            raise SystemExit(f"[FATAL] '{col}' non ha un bundle collegato; impossibile estendere.")
        ensure_value_in_bundle(args.base, hdrs, meta["bundle_id"], meta["bundle_type"], value)
        # Refresh allowed cache
        attached[col]["allowed"][value] = "NEW"

    # 3) Idempotenza summaries esistenti
    existing = set()
    if args.idempotent and not args.dry_run:
        existing = fetch_existing_summaries(args.base, hdrs, args.short)
        print(f"[IDEMPOTENT] Summary già presenti: {len(existing)}")

    # 4) Crea tutte le issues
    excel_to_yid: Dict[int, str] = {}
    created_now: set = set()
    for it in parsed["issues"]:
        base_summary = it["summary"].strip()
        summary = f"{args.prefix} {base_summary}".strip() if args.prefix else base_summary
        if args.idempotent and summary in existing:
            print(f"[SKIP] '{summary}' (già presente)")
            continue

        cf_payload: List[Dict] = []
        for col, val in it["fields"].items():
            if val is None or col not in cf_name_to_type:
                continue
            ctype = cf_name_to_type[col]; kind = cf_name_to_kind[col]
            if kind in ("enum", "state"):
                ensure_allowed_or_extend(col, val)
                cf_payload.append({"name": col, "$type": ctype, "value": {"name": val}})
            else:
                cf_payload.append({"name": col, "$type": ctype, "value": val})

        res = create_issue(args.base, hdrs, proj["id"], summary, description="", custom_fields_payload=cf_payload, dry=args.dry_run)
        excel_to_yid[it["excel_id"]] = res["id"]
        created_now.add(it["excel_id"])

    # 5) Link gerarchici (inward: subtask of) – solo per child appena creati
    subtask_inward = get_subtask_inward_linktype(args.base, hdrs)
    link_count = 0
    for child_x, parent_x in parsed["links"]:
        if child_x not in created_now:
            continue
        child_id = excel_to_yid.get(child_x)
        parent_id = excel_to_yid.get(parent_x)
        if not child_id or not parent_id:
            print(f"[WARN] Impossibile linkare child={child_x} parent={parent_x} (id mancanti).")
            continue
        link_subtask_of(args.base, hdrs, child_id, parent_id, subtask_inward, args.dry_run)
        link_count += 1

    print(f"[DONE] Issues creati: {len(created_now)} | Link 'subtask of': {link_count}")

if __name__ == "__main__":
    main()
