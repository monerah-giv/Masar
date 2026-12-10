// Ad selection, availability and request periods for the web app: `node --test tests/ads.test.mjs` (run tools/build.py first).
// Uses the sample ad book in tests/fixtures, expanded by the same build code the site uses.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import vm from "node:vm";

const root = new URL("..", import.meta.url).pathname;
const html = readFileSync(new URL("../dist/index.html", import.meta.url), "utf8");
function slice(from, to) {
  const a = html.indexOf(from), b = html.indexOf(to, a);
  assert.ok(a > 0 && b > a, `marker not found: ${from} … ${to}`);
  return html.slice(a, b);
}
const feed = execFileSync("python3", ["-c", `
import json, sys; sys.path.insert(0, "tools"); import build
load = build.load
print(json.dumps(build.ads_feed(load("network.json"), json.load(open("tests/fixtures/ads.sample.json")), load("strings.json"), load("app.json"))))
`], { cwd: root, encoding: "utf8" });

const ctx = vm.createContext({ navigator: { languages: ["en"] }, Intl, Math, JSON, Map, Set, Object, Array, Number, String, Date });
vm.runInContext(
  slice("const NET = ", "/* ---------- fares ---------- */") +
  "\nconst ADS = " + feed + ";\n" +
  slice("const todayISO", "const loc = ") +
  "\nglobalThis.api = { ADS, LBY, NET, hash01, adsAt, freeSlots, periodEnd, coverage, tierOf, addDays, todayISO };", ctx);
const E = ctx.api;

test("rotation hash matches the iOS app (AdsTests.testHashMatchesTheWebApp)", () => {
  assert.equal(E.hash01("demo-qasr-1|qasrhokm|2026-10-20"), 0.95095232955645770);
  assert.equal(E.hash01("مقهى|kafd|2027-01-01"), 0.57876523805316538);
});

test("line campaigns are expanded to every station on the line", () => {
  const c = E.ADS.campaigns.find(x => x.id === "demo-line4");
  assert.deepEqual([...c.stations], [...E.LBY[4].stations]);
});

test("only campaigns running that day at that station are shown", () => {
  assert.equal(E.adsAt("qasrhokm", "2026-09-30", 5).length, 0);
  assert.deepEqual([...E.adsAt("qasrhokm", "2026-10-05", 5).map(c => c.id)], ["demo-qasr-1"]);
  assert.equal(E.adsAt("qasrhokm", "2026-10-20", 5).length, 2);
  assert.equal(E.adsAt("qasrhokm", "2027-01-01", 5).length, 0);
  assert.equal(E.adsAt("malaz", "2026-10-20", 5).length, 0);
  assert.deepEqual([...E.adsAt("t12", "2026-10-20", 5).map(c => c.id)], ["demo-line4"]);
});

test("rotation is stable within a day and follows the weights", () => {
  assert.equal(E.adsAt("qasrhokm", "2026-10-20")[0].id, E.adsAt("qasrhokm", "2026-10-20")[0].id);
  let heavy = 0, n = 0;
  for (let d = "2026-10-10"; d <= "2026-10-31"; d = E.addDays(d, 1)) {
    n++; if (E.adsAt("qasrhokm", d)[0].id === "demo-qasr-2") heavy++;   // weight 2 vs 1
  }
  assert.ok(heavy / n > 0.45 && heavy / n < 0.9, `weight-2 share ${heavy}/${n}`);
});

test("an ad shows only while paid for; suspended, unpaid and cancelled ads never show", () => {
  assert.deepEqual([...E.adsAt("qasrhokm", "2026-10-31", 5).map(c => c.id)].sort(), ["demo-qasr-1", "demo-qasr-2"]);
  assert.deepEqual([...E.adsAt("qasrhokm", "2026-11-01", 5).map(c => c.id)], ["demo-qasr-1"]);   // paid to Oct 31
  assert.equal(E.adsAt("malaz", "2026-11-01", 5).length, 0);                                     // suspended
  assert.equal(E.adsAt("owd", "2026-11-01", 5).length, 0);                                       // never paid
  assert.ok(!E.ADS.campaigns.some(c => c.id === "demo-cancelled"));                              // dropped at build
  E.ADS.graceDays = 2;
  assert.equal(E.adsAt("qasrhokm", "2026-11-02", 5).length, 2);
  assert.equal(E.adsAt("qasrhokm", "2026-11-03", 5).length, 1);
  E.ADS.graceDays = 0;
});

test("free slots account for every overlapping booking", () => {
  assert.equal(E.freeSlots("malaz", "2026-10-01", "2026-12-31"), 1);   // a suspended booking still holds its slot
  assert.equal(E.freeSlots("malaz", "2027-01-01", "2027-01-07"), 2);
  assert.equal(E.freeSlots("qasrhokm", "2026-10-01", "2026-10-05"), 1);
  assert.equal(E.freeSlots("qasrhokm", "2026-10-01", "2026-10-15"), 0);   // second booking starts on the 10th
  assert.equal(E.freeSlots("qasrhokm", "2027-01-01", "2027-01-28"), 2);
});

test("the public feed and site carry no prices", () => {
  for (const k of ["rates", "durations", "packages"]) assert.equal(E.ADS[k], undefined, k);
  const kit = readFileSync(new URL("../dist/site/advertise/index.html", import.meta.url), "utf8");
  assert.doesNotMatch(kit, /ريال|SAR\s?\d/);
});

test("a request runs a week, a month or a year from its start (last day included)", () => {
  assert.equal(E.periodEnd("2027-01-03", "week"), "2027-01-09");
  assert.equal(E.periodEnd("2027-01-03", "month"), "2027-02-02");
  assert.equal(E.periodEnd("2027-01-31", "month"), "2027-02-27");   // no 31 February: ends the day before the 28th
  assert.equal(E.periodEnd("2027-12-15", "month"), "2028-01-14");
  assert.equal(E.periodEnd("2027-01-03", "year"), "2028-01-02");
  assert.equal(E.periodEnd("2028-02-29", "year"), "2029-02-27");
});

test("coverage: chosen stations, every station of the chosen lines, or the whole network", () => {
  assert.deepEqual([...E.coverage({ pkg: "stations", stations: ["kafd", "stc", "nope"] })], ["kafd", "stc"]);
  const two = E.coverage({ pkg: "lines", lines: [4, 6] });
  assert.equal(new Set(two).size, two.length);                       // shared stations counted once
  assert.ok(E.LBY[4].stations.every(id => two.includes(id)) && E.LBY[6].stations.every(id => two.includes(id)));
  assert.equal(E.coverage({ pkg: "network" }).length, 83);
});

test("ad links reach riders only over https (no javascript:, data: or http:)", () => {
  const c2 = vm.createContext({ URL });
  vm.runInContext(slice("function adLink(", "const walkURL") + "\nglobalThis.adLink = adLink;", c2);
  const link = url => c2.adLink({ id: "t", url }, "kafd");
  assert.match(link("https://shop.example/a"), /^https:\/\/shop\.example\/a\?utm_source=masar/);
  for (const bad of ["javascript:alert(1)", "JavaScript:alert(1)", "data:text/html,x", "http://shop.example", "not a url"])
    assert.equal(link(bad), "", bad);
});
