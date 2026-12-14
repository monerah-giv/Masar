"""Feasibility probe: bus stops and shared bikes/scooters near Riyadh Metro stations (OpenStreetMap + public GBFS)."""
import json, math, sys, urllib.request, urllib.parse, csv, io, time
net = json.load(open("data/network.json"))
S = net["stations"]
la = [s["lat"] for s in S]; lo = [s["lng"] for s in S]
bbox = (min(la) - 0.03, min(lo) - 0.03, max(la) + 0.03, max(lo) + 0.03)
UA = {"User-Agent": "masar-feasibility-probe/1.0 (https://masarmetro.app)"}

def get(url, data=None, timeout=180):
    req = urllib.request.Request(url, data=data, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read()

out = {"generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "bbox": bbox, "stations": len(S),
       "stationGeo": {g: sum(1 for s in S if s["geo"] == g) for g in {s["geo"] for s in S}}}

b = ",".join(str(x) for x in bbox)
q = f"""[out:json][timeout:120];
(
 node["highway"="bus_stop"]({b});
 node["public_transport"="platform"]["bus"="yes"]({b});
 node["public_transport"="stop_position"]["bus"="yes"]({b});
 nwr["amenity"="bicycle_rental"]({b});
 nwr["amenity"="kick-scooter_rental"]({b});
 nwr["amenity"="kick-scooter_parking"]({b});
 nwr["amenity"="mobility_hub"]({b});
);
out center tags;"""
els = []
import os
if os.environ.get("OSM_GEOJSON") and os.path.exists(os.environ["OSM_GEOJSON"]):
    gjf = json.load(open(os.environ["OSM_GEOJSON"]))
    for f in gjf["features"]:
        geom = f["geometry"]; c = geom["coordinates"]
        while isinstance(c[0], list): c = c[0]
        els.append({"lat": c[1], "lon": c[0], "tags": f.get("properties", {})})
    out["osmSource"] = {"file": "geofabrik gcc-states", "features": len(els)}
for ep in ([] if els else ("https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter",
           "https://maps.mail.ru/osm/tools/overpass/api/interpreter", "https://overpass-api.de/api/interpreter",
           "https://overpass.kumi.systems/api/interpreter")):
    try:
        time.sleep(3)
        st, body = get(ep, urllib.parse.urlencode({"data": q}).encode())
        els = json.loads(body)["elements"]; out["overpass"] = {"endpoint": ep, "status": st, "elements": len(els)}; break
    except Exception as e:
        out.setdefault("overpassErrors", []).append(f"{ep}: {e}")

if not els:
    # Fallback: the main OSM API, one small box (about 900 m around) per station, one request a second.
    got, errs = {}, []
    want = lambda t: t.get("highway") == "bus_stop" or (t.get("public_transport") in ("platform", "stop_position") and t.get("bus") == "yes") \
        or t.get("amenity") in ("bicycle_rental", "kick-scooter_rental", "kick-scooter_parking", "mobility_hub")
    for s in S:
        d = 0.0085
        url = f"https://api.openstreetmap.org/api/0.6/map.json?bbox={s['lng']-d:.5f},{s['lat']-d:.5f},{s['lng']+d:.5f},{s['lat']+d:.5f}"
        try:
            st, body = get(url, timeout=60)
            for e in json.loads(body).get("elements", []):
                if e.get("type") == "node" and want(e.get("tags", {})): got[e["id"]] = e
        except Exception as ex:
            errs.append(f"{s['id']}: {str(ex)[:80]}")
        time.sleep(1)
    els = list(got.values()); out["osmSource"] = {"file": "api.openstreetmap.org per-station boxes", "nodes": len(els), "errors": errs[:5], "errorCount": len(errs)}

def pos(e): return (e["lat"], e["lon"]) if "lat" in e else (e["center"]["lat"], e["center"]["lon"])
def dist(a, b):
    R = 6371000; p1, p2 = math.radians(a[0]), math.radians(b[0]); dp = p2 - p1; dl = math.radians(b[1] - a[1])
    return 2 * R * math.asin(math.sqrt(math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2))

bus, micro, seen = [], [], set()
for e in els:
    t = e.get("tags", {}); key = (round(pos(e)[0], 5), round(pos(e)[1], 5))
    if t.get("amenity") in ("bicycle_rental", "kick-scooter_rental", "kick-scooter_parking", "mobility_hub"):
        micro.append({"p": pos(e), "kind": t.get("amenity"), "name": t.get("name") or t.get("name:ar") or t.get("operator") or "", "operator": t.get("operator", "")})
    elif not (t.get("highway") == "bus_stop" or t.get("bus") == "yes") or t.get("railway") or t.get("subway") == "yes" or t.get("train") == "yes" or t.get("light_rail") == "yes":
        continue
    elif key not in seen:
        seen.add(key)
        bus.append({"p": pos(e), "name": t.get("name:ar") or t.get("name") or t.get("name:en") or "", "ref": t.get("ref", ""),
                    "shelter": t.get("shelter", ""), "network": t.get("network", ""), "operator": t.get("operator", "")})
out["busStops"] = {"total": len(bus), "named": sum(1 for x in bus if x["name"]),
                   "withNetworkOrOperator": sum(1 for x in bus if x["network"] or x["operator"]),
                   "networks": sorted({x["network"] or x["operator"] for x in bus if x["network"] or x["operator"]})[:20]}
out["micromobilityOSM"] = {"total": len(micro), "items": [{"kind": m["kind"], "name": m["name"], "operator": m["operator"],
                            "nearestStation": min(S, key=lambda s: dist(m["p"], (s["lat"], s["lng"])))["ar"],
                            "meters": round(min(dist(m["p"], (s["lat"], s["lng"])) for s in S))} for m in micro][:60]}

per, buckets = [], {"0-200": 0, "200-400": 0, "400-800": 0, "none<=800": 0}
for s in S:
    d = sorted((dist((s["lat"], s["lng"]), x["p"]), x) for x in bus)
    near = [(round(m), x) for m, x in d if m <= 800][:3]
    first = d[0][0] if d else None
    if first is None or first > 800: buckets["none<=800"] += 1
    elif first <= 200: buckets["0-200"] += 1
    elif first <= 400: buckets["200-400"] += 1
    else: buckets["400-800"] += 1
    per.append({"id": s["id"], "ar": s["ar"], "geo": s["geo"], "count400": sum(1 for m, _ in d if m <= 400),
                "count800": sum(1 for m, _ in d if m <= 800),
                "nearest": [{"m": m, "walkMin": round(m * 1.25 / 80, 1), "name": x["name"], "ref": x["ref"], "shelter": x["shelter"]} for m, x in near]})
out["nearestBucket"] = buckets
out["busStopsAll"] = [{"lat": round(x["p"][0], 6), "lng": round(x["p"][1], 6), "name": x["name"], "ref": x["ref"], "shelter": x["shelter"], "network": x["network"] or x["operator"]} for x in bus]
out["perStation"] = per

g = {}
for name, url in [("dott_sa", "https://gbfs.api.ridedott.com/public/v2/countries/sa/gbfs.json"),
                  ("dott_riyadh", "https://gbfs.api.ridedott.com/public/v2/riyadh/gbfs.json"),
                  ("dott_versions", "https://gbfs.api.ridedott.com/public/v2/gbfs_versions.json")]:
    try:
        st, body = get(url, timeout=30); g[name] = {"status": st, "body": body[:600].decode("utf-8", "replace")}
    except Exception as e:
        g[name] = {"error": str(e)[:200]}
try:
    st, body = get("https://raw.githubusercontent.com/MobilityData/gbfs/master/systems.csv", timeout=60)
    rows = list(csv.DictReader(io.StringIO(body.decode("utf-8", "replace"))))
    g["mobilitydata_catalog"] = {"rows": len(rows), "saudi": [r for r in rows if (r.get("Country Code") or "").strip().upper() == "SA"
                                   or any(c in (r.get("Location") or "") for c in ("Riyadh", "Jeddah", "Medina", "Madinah", "AlUla", "Diriyah", "Dammam"))]}
except Exception as e:
    g["mobilitydata_catalog"] = {"error": str(e)[:200]}
def gj(url):
    st, body = get(url, timeout=60); return json.loads(body)
for sysid in ("riyadh", "sbf", "stc-city"):
  try:
    disc = gj(f"https://gbfs.api.ridedott.com/public/v2/{sysid}/gbfs.json")
    feeds = {f["name"]: f["url"] for f in next(iter(disc["data"].values()))["feeds"]}
    info = gj(feeds["system_information"])["data"] if "system_information" in feeds else {}
    vt = gj(feeds["vehicle_types"])["data"]["vehicle_types"] if "vehicle_types" in feeds else []
    fb = gj(feeds["free_bike_status"]); bikes = fb["data"]["bikes"]
    types = {v["vehicle_type_id"]: v.get("form_factor", "") + "/" + v.get("propulsion_type", "") for v in vt}
    near = []
    for s in S:
        ds = [(dist((s["lat"], s["lng"]), (b["lat"], b["lon"])), b) for b in bikes if "lat" in b]
        c300 = [b for m, b in ds if m <= 300]; c500 = [b for m, b in ds if m <= 500]
        near.append({"ar": s["ar"], "n300": len(c300), "n500": len(c500),
                     "kinds300": sorted({types.get(b.get("vehicle_type_id"), "?") for b in c300})})
    near.sort(key=lambda x: -x["n500"])
    lats = [b["lat"] for b in bikes if "lat" in b]; lons = [b["lon"] for b in bikes if "lon" in b]
    g[f"dott_{sysid}_live"] = {"feeds": sorted(feeds), "system": {k: info.get(k) for k in ("name", "operator", "system_id", "timezone", "license_url", "language")},
        "vehicleTypes": types, "vehicles": len(bikes), "ttl": fb.get("ttl"), "last_updated": fb.get("last_updated"),
        "extent": [min(lats), min(lons), max(lats), max(lons)] if lats else None,
        "available": sum(1 for b in bikes if not b.get("is_disabled") and not b.get("is_reserved")),
        "stationsWithVehicleWithin300m": sum(1 for x in near if x["n300"]), "stationsWithVehicleWithin500m": sum(1 for x in near if x["n500"]),
        "top": near[:15], "positions": [{"lat": b["lat"], "lng": b["lon"], "type": b.get("vehicle_type_id"), "range": b.get("current_range_meters")} for b in bikes if "lat" in b], "fieldsSample": sorted(bikes[0].keys()) if bikes else []}
  except Exception as e:
    g[f"dott_{sysid}_live"] = {"error": str(e)[:300]}
out["gbfs"] = g
try:
    st, body = get("https://rcrc.opendatasoft.com/api/explore/v2.1/catalog/datasets?where=search(%22metro%22)&limit=20&select=dataset_id", timeout=60)
    rc = json.loads(body); out["rcrcStations"] = {"catalog": rc}
    json.dump(rc, open(sys.argv[1].replace(".json", "-rcrc-stations.json"), "w"), ensure_ascii=False, indent=1)
except Exception as e:
    out["rcrcStations"] = {"error": str(e)[:200]}
json.dump(out, open(sys.argv[1], "w"), ensure_ascii=False, indent=1)
print(json.dumps({k: v for k, v in out.items() if k not in ("perStation", "micromobilityOSM", "gbfs", "overpassErrors")}, ensure_ascii=False))
print("per-station sample:", json.dumps([x for x in out["perStation"] if x["nearest"]][:6], ensure_ascii=False)[:1500])
print("micromobility OSM:", out["micromobilityOSM"]["total"])
for k, v in g.items(): print(k, json.dumps(v, ensure_ascii=False)[:300])
print("rcrc:", json.dumps(out["rcrcStations"], ensure_ascii=False)[:900])
for k in ("riyadh", "sbf", "stc-city"):
    d = g.get(f"dott_{k}_live", {}); print("dott", k, json.dumps({x: d.get(x) for x in ("vehicles", "available", "extent", "stationsWithVehicleWithin300m", "stationsWithVehicleWithin500m", "error")}, ensure_ascii=False), [t for t in d.get("top", []) if t["n500"]][:8])
print("saudi catalog:", json.dumps(g.get("mobilitydata_catalog", {}).get("saudi"), ensure_ascii=False)[:1500])
