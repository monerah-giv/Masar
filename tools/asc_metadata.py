#!/usr/bin/env python3
"""Push the App Store text in ios/AppStore/metadata.json to App Store Connect.

    python3 tools/asc_metadata.py --dry-run          # print what would be sent, no network
    python3 tools/asc_metadata.py                    # needs ASC_KEY_ID, ASC_ISSUER_ID, ASC_KEY_P8
    python3 tools/asc_metadata.py --check            # only test the API key and the app record, then stop
    python3 tools/asc_metadata.py --status           # review and release state of the latest versions

What it sets, for each language the store accepts:
  - App Information: name, subtitle, privacy policy URL, and the two categories
  - The version being prepared: description, keywords, promotional text, support and marketing URLs,
    and its version number (MARKETING_VERSION in ios/project.yml)

Languages the store does not offer for the account are reported and skipped; the run goes on.
The app record must already exist in App Store Connect with the bundle ID below.
"""
import argparse
import json
import os
import pathlib
import re
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
API = "https://api.appstoreconnect.apple.com/v1"
BUNDLE_ID = "app.masarmetro.ios"
LIMITS = {"name": 30, "subtitle": 30, "keywords": 100, "promotionalText": 170, "description": 4000, "whatsNew": 4000}
CATEGORIES = {"Navigation": "NAVIGATION", "Travel": "TRAVEL"}
EDITABLE = {"PREPARE_FOR_SUBMISSION", "DEVELOPER_REJECTED", "REJECTED", "METADATA_REJECTED", "INVALID_BINARY"}


def load():
    meta = json.loads((ROOT / "ios/AppStore/metadata.json").read_text(encoding="utf-8"))
    spec = (ROOT / "ios/project.yml").read_text(encoding="utf-8")
    version = re.search(r'MARKETING_VERSION:\s*"([^"]+)"', spec).group(1)
    return meta, version


def plan(meta, version):
    """Build every payload from metadata.json. Pure, so it is unit-tested without network."""
    urls = meta["urls"]
    info, ver, problems = {}, {}, []
    for locale, t in meta["localizations"].items():
        for field, limit in LIMITS.items():
            if len(t.get(field, "")) > limit:
                problems.append(f"{locale}.{field} is {len(t[field])} characters, limit {limit}")
        info[locale] = {"name": t["name"], "subtitle": t["subtitle"], "privacyPolicyUrl": urls["privacyPolicy"]}
        ver[locale] = {
            "description": t["description"],
            "keywords": t["keywords"],
            "promotionalText": t["promotionalText"],
            "supportUrl": urls["support"],
            "marketingUrl": urls["marketing"],
        }
        # "What's New" exists only for updates; App Store Connect refuses it on a first version.
        if t.get("whatsNew") and version != "1.0.0":
            ver[locale]["whatsNew"] = t["whatsNew"]
    cats = {"primaryCategory": CATEGORIES[meta["primaryCategory"]],
            "secondaryCategory": CATEGORIES[meta["secondaryCategory"]]}
    return {"version": version, "info": info, "versionText": ver, "categories": cats, "problems": problems}


def key_id_from(value):
    """The Key ID is 10 capital letters/digits. Accept it pasted as the .p8 file name too (AuthKey_XXXXXXXXXX.p8)."""
    import re
    m = re.search(r"[A-Z0-9]{10}", value)
    return m.group(0) if m else value.strip()


class Client:
    def __init__(self):
        import jwt        # PyJWT, with cryptography for ES256
        import requests
        self.requests = requests
        key_id, issuer = key_id_from(os.environ["ASC_KEY_ID"]), os.environ["ASC_ISSUER_ID"].strip()
        key = os.environ["ASC_KEY_P8"].replace("\r", "").strip()
        from cryptography.hazmat.primitives.serialization import load_pem_private_key
        try:
            if "BEGIN PRIVATE KEY" not in key:      # accept the .p8 file pasted as is, or base64 of it
                import base64
                key = base64.b64decode(key).decode()
            load_pem_private_key(key.encode(), password=None)
        except Exception:
            sys.exit("::error::ASC_KEY_P8 is not a readable private key. Paste the whole .p8 file, "
                     "from -----BEGIN PRIVATE KEY----- to -----END PRIVATE KEY-----, into the secret again.")
        now = int(time.time())
        token = jwt.encode({"iss": issuer, "iat": now, "exp": now + 1100, "aud": "appstoreconnect-v1"},
                           key, algorithm="ES256", headers={"kid": key_id, "typ": "JWT"})
        self.h = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    def call(self, method, path, body=None, ok=(200, 201, 204)):
        r = self.requests.request(method, API + path, headers=self.h, json=body, timeout=60)
        if r.status_code not in ok:
            detail = "; ".join(e.get("detail") or e.get("title", "") for e in r.json().get("errors", [])) if r.content else ""
            raise RuntimeError(f"{method} {path} -> {r.status_code}: {detail}")
        return r.json() if r.content else {}


def push(p, dry):
    if dry:
        print(json.dumps(p, ensure_ascii=False, indent=1))
        return 0
    c = Client()
    apps = c.call("GET", f"/apps?filter[bundleId]={BUNDLE_ID}")["data"]
    if not apps:
        sys.exit(f"No app with bundle ID {BUNDLE_ID} in App Store Connect. Create the app record first (docs/APPSTORE.md).")
    app = apps[0]["id"]
    skipped = []

    # The version being prepared: create it if the app has none, then set its number and text.
    vers = c.call("GET", f"/apps/{app}/appStoreVersions?filter[platform]=IOS&limit=20")["data"]
    state = lambda v: v["attributes"].get("appVersionState") or v["attributes"].get("appStoreState")
    ver = next((v for v in vers if state(v) in EDITABLE), None)
    if ver is None:
        ver = c.call("POST", "/appStoreVersions", {"data": {"type": "appStoreVersions",
                     "attributes": {"platform": "IOS", "versionString": p["version"]},
                     "relationships": {"app": {"data": {"type": "apps", "id": app}}}}})["data"]
    elif ver["attributes"]["versionString"] != p["version"]:
        c.call("PATCH", f"/appStoreVersions/{ver['id']}", {"data": {"type": "appStoreVersions", "id": ver["id"],
               "attributes": {"versionString": p["version"]}}})
    have = {l["attributes"]["locale"]: l["id"] for l in
            c.call("GET", f"/appStoreVersions/{ver['id']}/appStoreVersionLocalizations?limit=50")["data"]}
    for locale, attrs in p["versionText"].items():
        try:
            if locale in have:
                c.call("PATCH", f"/appStoreVersionLocalizations/{have[locale]}",
                       {"data": {"type": "appStoreVersionLocalizations", "id": have[locale], "attributes": attrs}})
            else:
                c.call("POST", "/appStoreVersionLocalizations", {"data": {"type": "appStoreVersionLocalizations",
                       "attributes": {"locale": locale, **attrs},
                       "relationships": {"appStoreVersion": {"data": {"type": "appStoreVersions", "id": ver["id"]}}}}})
            print(f"version   {locale}: ok")
        except RuntimeError as e:
            skipped.append(f"version {locale}: {e}")

    # App Information (categories, name, subtitle, privacy URL) can change only on an editable appInfo.
    # Once the app is live, Apple makes one when a new version is prepared (done above); without it, skip.
    infos = c.call("GET", f"/apps/{app}/appInfos")["data"]
    live = ("READY_FOR_DISTRIBUTION", "READY_FOR_SALE", "PENDING_RELEASE", "IN_REVIEW", "WAITING_FOR_REVIEW")
    info = next((i for i in infos if (i["attributes"].get("state") or i["attributes"].get("appStoreState")) not in live), None)
    if info is None:
        skipped.append("app info: only the live copy exists, so the name, subtitle and categories were left as they are")
    else:
        try:
            c.call("PATCH", f"/appInfos/{info['id']}", {"data": {"type": "appInfos", "id": info["id"], "relationships": {
                k: {"data": {"type": "appCategories", "id": v}} for k, v in p["categories"].items()}}})
        except RuntimeError as e:
            skipped.append(f"categories: {e}")
        have = {l["attributes"]["locale"]: l["id"] for l in
                c.call("GET", f"/appInfos/{info['id']}/appInfoLocalizations?limit=50")["data"]}
        for locale, attrs in p["info"].items():
            try:
                if locale in have:
                    c.call("PATCH", f"/appInfoLocalizations/{have[locale]}",
                           {"data": {"type": "appInfoLocalizations", "id": have[locale], "attributes": attrs}})
                else:
                    c.call("POST", "/appInfoLocalizations", {"data": {"type": "appInfoLocalizations",
                           "attributes": {"locale": locale, **attrs},
                           "relationships": {"appInfo": {"data": {"type": "appInfos", "id": info["id"]}}}}})
                print(f"app info  {locale}: ok")
            except RuntimeError as e:
                skipped.append(f"app info {locale}: {e}")

    for s in skipped:
        print(f"::warning::skipped {s}")
    return 0


def diagnose(r):
    """Describe the three key values without revealing them, plus Apple's own reason."""
    import hashlib, re
    from cryptography.hazmat.primitives import serialization
    kid = key_id_from(os.environ["ASC_KEY_ID"])
    iss = os.environ["ASC_ISSUER_ID"].strip()
    raw = os.environ["ASC_KEY_P8"]
    print("Diagnostics (no secret values are printed):")
    print(f"  ASC_KEY_ID: {len(kid)} characters; looks like a Key ID (10 capital letters/digits): "
          f"{bool(re.fullmatch(r'[A-Z0-9]{10}', kid))}")
    print(f"  ASC_ISSUER_ID: {len(iss)} characters; looks like an Issuer ID (UUID with dashes): "
          f"{bool(re.fullmatch(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}', iss.lower()))}")
    if re.fullmatch(r"[A-Z0-9]{10}", iss):
        print("  ASC_ISSUER_ID looks like a Key ID or Team ID, not an Issuer ID.")
    key = raw.replace("\r", "").strip()
    if "BEGIN PRIVATE KEY" not in key:
        import base64
        key = base64.b64decode(key).decode()
    k = serialization.load_pem_private_key(key.encode(), password=None)
    pub = k.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    print(f"  ASC_KEY_P8: {key.count(chr(10)) + 1} lines; curve {getattr(k, 'curve', None).name if hasattr(k, 'curve') else 'not EC'}; "
          f"public key fingerprint {hashlib.sha256(pub).hexdigest()[:12]}")
    try:
        errs = r.json().get("errors", [])
        for e in errs:
            print(f"  Apple says: {e.get('code')} - {e.get('title')} - {e.get('detail')}")
    except Exception:
        print(f"  Apple says: {r.text[:200]}")


def check():
    """Test the key against App Store Connect and say plainly what is wrong, before the slow build."""
    c = Client()
    r = c.requests.get(API + f"/apps?filter[bundleId]={BUNDLE_ID}", headers=c.h, timeout=60)
    if r.status_code == 401:
        diagnose(r)
        sys.exit("::error::App Store Connect rejected the API key (401). ASC_ISSUER_ID, ASC_KEY_ID and ASC_KEY_P8 "
                 "do not belong together, or the key was revoked. Copy Issuer ID and Key ID again from "
                 "App Store Connect > Users and Access > Integrations > Team Keys; the Key ID must be the one "
                 "in the name of the .p8 file (AuthKey_<KeyID>.p8).")
    if r.status_code == 403:
        sys.exit("::error::The API key is valid but not allowed (403). Give it Admin access, and accept any "
                 "pending agreement at developer.apple.com/account and in App Store Connect > Business.")
    if r.status_code != 200:
        sys.exit(f"::error::App Store Connect answered {r.status_code}: {r.text[:300]}")
    apps = r.json()["data"]
    if not apps:
        sys.exit(f"::error::The key works, but there is no app with bundle ID {BUNDLE_ID} in App Store Connect. "
                 "Create the app record (docs/APPSTORE.md, step 3).")
    b = c.requests.get(API + f"/bundleIds?filter[identifier]={BUNDLE_ID}", headers=c.h, timeout=60)
    if b.status_code != 200 or not b.json().get("data"):
        sys.exit(f"::error::The key cannot see bundle ID {BUNDLE_ID} ({b.status_code}). It needs Admin access.")
    print(f"API key OK. App record: {apps[0]['attributes']['name']} ({BUNDLE_ID}).")
    return 0


STATES = {
    "PREPARE_FOR_SUBMISSION": "being prepared, not submitted",
    "READY_FOR_REVIEW": "submitted, waiting to enter the review queue",
    "WAITING_FOR_REVIEW": "waiting for review",
    "IN_REVIEW": "in review now",
    "PENDING_DEVELOPER_RELEASE": "APPROVED, waiting for you to press Release This Version",
    "PENDING_APPLE_RELEASE": "approved, Apple will release it",
    "PROCESSING_FOR_APP_STORE": "approved, being prepared for the store",
    "READY_FOR_SALE": "LIVE on the App Store",
    "READY_FOR_DISTRIBUTION": "LIVE on the App Store",
    "REJECTED": "REJECTED, read the message in App Store Connect > App Review",
    "METADATA_REJECTED": "store text rejected, read the message in App Store Connect > App Review",
    "DEVELOPER_REJECTED": "withdrawn from review by you",
    "INVALID_BINARY": "the build was refused",
}


def status():
    """Print where the latest versions and review submissions stand. Read-only."""
    c = Client()
    apps = c.call("GET", f"/apps?filter[bundleId]={BUNDLE_ID}")["data"]
    if not apps:
        sys.exit(f"::error::No app with bundle ID {BUNDLE_ID}.")
    app = apps[0]["id"]
    vs = c.call("GET", f"/apps/{app}/appStoreVersions?limit=3&fields[appStoreVersions]=versionString,appStoreState,appVersionState,createdDate")
    for v in vs["data"]:
        a = v["attributes"]
        st = a.get("appVersionState") or a.get("appStoreState")
        print(f"::notice::Version {a['versionString']}: {st} ({STATES.get(st, st)})")
    try:
        subs = c.call("GET", f"/reviewSubmissions?filter[app]={app}&limit=3")
        for s in subs["data"]:
            a = s["attributes"]
            print(f"::notice::Review submission {a.get('submittedDate', '')[:16].replace('T', ' ')} UTC: {a.get('state')}")
    except RuntimeError as e:
        print(f"Review submissions not readable: {e}")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="print the payloads; no network")
    ap.add_argument("--check", action="store_true", help="test the API key and the app record, then stop")
    ap.add_argument("--status", action="store_true", help="print the review and release state, then stop")
    args = ap.parse_args()
    if args.status:
        sys.exit(status())
    if args.check:
        sys.exit(check())
    meta, version = load()
    p = plan(meta, version)
    if p["problems"]:
        sys.exit("Fix ios/AppStore/metadata.json first:\n  " + "\n  ".join(p["problems"]))
    sys.exit(push(p, args.dry_run))


if __name__ == "__main__":
    main()
