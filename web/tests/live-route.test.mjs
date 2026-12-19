import assert from "node:assert/strict";
import { build } from "esbuild";
const result = await build({
  stdin: { contents: 'export * from "./standalone/live-route.ts"; export {ForecastView} from "./standalone/environment-insights.tsx"; export {renderToStaticMarkup} from "react-dom/server"; export {createElement} from "react";', resolveDir: process.cwd(), loader: "ts" },
  bundle: true, write: false, platform: "node", format: "cjs", jsx: "automatic",
});
// A single bundle keeps the renderer and component on the same React instance.
const { createRequire } = await import("node:module");
const bundle = { exports: {} };
new Function("module", "exports", "require", result.outputFiles[0].text)(bundle, bundle.exports, createRequire(import.meta.url));
const { readRoute, routeHash, selectedCage, ForecastView, createElement, renderToStaticMarkup } = bundle.exports;
const cages = [{id: "first", sampledAt: null}, {id: "measured", sampledAt: "2026-10-06T00:00:00Z"}];
assert.equal(selectedCage(cages, "missing"), undefined);
assert.equal(selectedCage(cages, "first").id, "first");
assert.equal(selectedCage(cages, "").id, "measured");
assert.equal(selectedCage([], ""), undefined);
for (const hash of ["#presentation", "#history/first?section=device", "#history/first?section=care", "#history/first", "#environment/first?mode=forecast", "#environment/first?mode=spatial", "#home/first"]) {
  assert.equal(routeHash(readRoute(hash)), hash);
}
assert.equal(readRoute("#history/first?section=bad").section, "overview");
assert.equal(readRoute("#environment/first?mode=bad").mode, "measured");
assert.equal(readRoute("#unknown/first").view, "home");
const cage = { ...cages[1], source: "sensor", stale: false, forecastEnabled:true, gateway: {status: "connected"} };
const forecast = {
  status: "ready", origin_at: cage.sampledAt, measured_at: "2026-10-05T23:59:58Z",
  generated_at: "2026-10-06T00:00:02Z", expires_at: "2026-10-06T00:05:00Z",
  model_id: "test-mlp", model_sha256: "b".repeat(64), observed_rh: 80,
  minutes_ahead: Array.from({length:60}, (_, i) => (i + 1) * 5),
  predicted_rh_percent: Array.from({length:60}, (_, i) => 80 - (i + 1) / 4),
  decision: {state:"unavailable", reason:"unverified_uncertainty", hardware_execution_allowed:false},
};
const render = (query, target = cage, now = Date.parse(forecast.generated_at)) =>
  renderToStaticMarkup(createElement(ForecastView, {cage:target, query, now, onMeasured() {}, onManagement() {}}));
const ready = render({data:forecast});
for (const label of ["기준 실측","80.0%", "77.0%", "74.0%", "65.0%", "test-mlp", "분무 판단 불가", "예측 오차 범위", "자동 작동시키지 않습니다"]) {
  assert.ok(ready.includes(label), label);
}
assert.equal(ready.match(/<option /g).length,60);
assert.equal(ready.match(/<polyline points="([^"]+)"/)[1].split(" ").length,61);
assert.match(render({}),/불러오는 중/);
assert.match(render({data:{status:"unavailable",reason:"history_incomplete"}}),/30분간/);
assert.match(render({data:forecast,error:"조회 권한이 없습니다."}),/조회 권한/);
assert.match(render({data:forecast},cage,Date.parse(forecast.expires_at)),/유효시간/);
for (const html of [
  render({data:forecast}, {...cage, forecastEnabled:false}),
  render({data:forecast}, {...cage, gateway:{status:"offline"}}),
  render({data:forecast}, {...cage, stale:true}),
  render({data:forecast}, {...cage, source:"simulation"}),
  render({data:forecast}, {...cage, configurationChanged:true}),
  render({data:forecast,error:"server"}), render({data:forecast,offline:true}),
  render({data:forecast},cage,Date.parse(forecast.expires_at)),
  ...[{observed_rh:null},{predicted_rh_percent:[90]}, {minutes_ahead:Array(60).fill(5)},
    {predicted_rh_percent:Array(60).fill(101)}, {model_sha256:""}, {generated_at:"invalid"},
    {measured_at:"2026-10-05T23:58:00Z"}, {expires_at:"2026-10-07T00:05:00Z"},
    {decision:{...forecast.decision, hardware_execution_allowed:true}}].map(change=>render({data:{...forecast,...change}})),
]) assert.doesNotMatch(html, /<polyline|test-mlp|65\.0%/);
console.log("Route and forecast checks passed: navigation, curve, expiration, unavailable and malformed data.");

assert.equal(readRoute("#history/first").section, "overview");
assert.equal(readRoute("#presentation").view, "presentation");
assert.equal(readRoute("#presentation").id, "");
assert.equal(routeHash({ view: "presentation", id: "first", section: "care", mode: "spatial" }), "#presentation");
assert.equal(readRoute(new URL("https://local.invalid/?care_saved=first#history/first?section=care").hash).section, "care");
