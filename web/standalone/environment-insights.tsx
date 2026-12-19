import { useEffect, useState } from "react";
import { ChartNoAxesCombined, Droplets } from "lucide-react";
import { dateTime, type Cage } from "./live-data";
import { Panel, Empty, Notice } from "./live-panels";
import { useLiveQuery, type LiveQueryResult } from "./use-live-query";

type Forecast = { status: "unavailable"; reason: string } | {
  status: "ready";
  origin_at: string;
  measured_at: string;
  generated_at: string;
  expires_at: string;
  observed_rh: number;
  model_id: string;
  model_sha256: string;
  minutes_ahead: number[];
  predicted_rh_percent: number[];
  decision: { state: "hold" | "unavailable" | "review"; reason: string; hardware_execution_allowed: false };
};
type Ready = Extract<Forecast, { status: "ready" }>;

const explanations: Record<string, string> = {
  not_configured: "이 사육장에는 습도 예측이 설정되지 않았습니다.",
  offline: "게이트웨이 연결이 끊겼습니다. 센서 수신을 기다립니다.",
  stale: "최근 측정값이 오래되어 예측을 표시하지 않습니다.",
  simulation: "가상 데이터로는 습도를 예측하지 않습니다.",
  sensor_error: "온도 또는 습도 센서에 오류가 있습니다. 측정 기록을 확인해 주세요.",
  history_incomplete: "최근 30분간 온도 세 지점과 습도 한 지점의 연속 실측 기록이 필요합니다.",
  configuration_changed: "센서 설정이 예측 모델의 기준과 다릅니다. 센서 위치와 단위를 확인해 주세요.",
  model_unavailable: "예측 모델을 불러올 수 없습니다.",
  waiting: "새 예측 결과를 기다립니다.",
};

function validForecast(data: Ready) {
  const validRH = (v: number) => Number.isFinite(v) && v >= 0 && v <= 100;
  const origin = Date.parse(data.origin_at);
  const measured = Date.parse(data.measured_at);
  const generated = Date.parse(data.generated_at);
  const expires = Date.parse(data.expires_at);
  return data.status === "ready" && data.decision?.hardware_execution_allowed === false &&
    ["hold", "unavailable", "review"].includes(data.decision.state) &&
    typeof data.model_id === "string" && data.model_id.length > 0 &&
    typeof data.model_sha256 === "string" && /^[0-9a-f]{64}$/i.test(data.model_sha256) &&
    origin - 30_000 <= measured && measured <= origin && origin <= generated &&
    generated < expires && expires - origin === 300_000 &&
    validRH(data.observed_rh) && Array.isArray(data.predicted_rh_percent) &&
    data.predicted_rh_percent.length === 60 && data.predicted_rh_percent.every(validRH) &&
    Array.isArray(data.minutes_ahead) && data.minutes_ahead.length === 60 &&
    data.minutes_ahead.every((minutes, i) => minutes === (i + 1) * 5);
}

const forecastClock = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});

function HumidityCurve({ data }: { data: Ready }) {
  const [index, select] = useState(60);
  const values = [data.observed_rh, ...data.predicted_rh_percent];
  const low = Math.max(0, Math.floor(Math.min(...values)) - 2);
  const high = Math.min(100, Math.ceil(Math.max(...values)) + 2);
  const y = (v: number) => 100 * (high - v) / (high - low);
  const origin = Date.parse(data.origin_at);
  return <>
    <div className="live-forecast-summary">
      {[0, 12, 24, 60].map(i => <div key={i}>
        <span>{i ? `${i / 12}시간 뒤 예측` : "기준 실측"}</span>
        <strong>{values[i].toFixed(1)}%</strong>
      </div>)}
    </div>
    <div className="live-forecast-plot" role="img" aria-label="기준 실측과 이후 5시간의 상대습도 예측. 아래에서 5분 단위로 값을 확인할 수 있습니다."
      onPointerMove={event => {
        const { left, width } = event.currentTarget.getBoundingClientRect();
        select(Math.max(1, Math.min(60, Math.round(60 * (event.clientX - left) / width))));
      }}>
      {[0, 1, 2, 3, 4].map(i => <div key={i} style={{ top: i * 25 + "%" }}>
        <span>{Number((high - (high - low) * i / 4).toFixed(1))}%</span>
      </div>)}
      <svg viewBox="0 0 60 100" preserveAspectRatio="none" aria-hidden="true">
        <polyline points={values.map((v, i) => i + "," + y(v)).join(" ")}
          fill="none" stroke="#226591" strokeWidth="2.5" strokeDasharray="7 4" vectorEffect="non-scaling-stroke" />
      </svg>
      <i style={{ top: y(data.observed_rh) + "%" }} />
      <i style={{ top: y(values[index]) + "%", left: index * 100 / 60 + "%" }} />
      <footer>{[0, 1, 2, 3, 4, 5].map(h => <span key={h} style={{ left: h * 20 + "%" }}>{h ? `${h}시간` : "기준"}</span>)}</footer>
    </div>
    <div className="live-forecast-readout">
      <label>예측 시각
        <select value={index} onChange={e => select(Number(e.target.value))}>
          {data.minutes_ahead.map((m, i) => <option key={m} value={i + 1}>{forecastClock.format(origin + m * 60_000)} KST (+{m}분)</option>)}
        </select>
      </label>
      <output>{values[index].toFixed(1)}%</output>
    </div>
    <p className="live-note">초록 점은 {dateTime(data.measured_at)} KST의 실측값입니다. 파란 점선은 5분 간격의 예상 상대습도입니다.</p>
  </>;
}

function message(cage: Cage, query: LiveQueryResult<Forecast>, now: number) {
  if (!cage.forecastEnabled) return explanations.not_configured;
  if (query.offline) return "인터넷 연결이 끊겼습니다. 연결되면 다시 조회합니다.";
  if (query.error) return query.error;
  const data = query.data;
  if (!data) return query.updatedAt ? "예측 결과를 확인할 수 없습니다." : "습도 예측을 불러오는 중입니다.";
  if (data.status === "unavailable") return Object.hasOwn(explanations, data.reason) ? explanations[data.reason] : "습도를 예측할 수 없습니다.";
  if (cage.source === "simulation") return explanations.simulation;
  if (cage.gateway.status !== "connected") return explanations.offline;
  if (cage.configurationChanged) return explanations.configuration_changed;
  if (cage.source !== "sensor" || cage.stale) return explanations.stale;
  if (!validForecast(data)) return "예측값 또는 시각을 확인할 수 없습니다.";
  if (Date.parse(data.expires_at) <= now) return "예측 유효시간이 지났습니다. 새 결과를 기다립니다.";
  return null;
}

type Props = { cage: Cage; onMeasured: () => void; onManagement: () => void };

export function ForecastView({ cage, onMeasured, onManagement, query, now }: Props & {
  query: LiveQueryResult<Forecast>; now: number;
}) {
  const notice = message(cage, query, now);
  const ready = !notice && query.data?.status === "ready" ? query.data : null;
  return <div className="live-insights-layout">
    <Panel title="5시간 습도 예측" icon={ChartNoAxesCombined} action={<button onClick={onMeasured}>실측 이력</button>}>
      {ready ? <HumidityCurve data={ready} /> : <Empty><span role="status">{notice}</span></Empty>}
    </Panel>
    <Panel title="예측 정보" icon={Droplets}>
      {ready ? <>
        <dl className="live-description">
          <dt>기준 시각</dt><dd>{dateTime(ready.origin_at)} KST</dd>
          <dt>생성 시각</dt><dd>{dateTime(ready.generated_at)} KST</dd>
          <dt>모델 버전</dt><dd title={ready.model_sha256}>MLP {ready.model_id} ({ready.model_sha256.slice(0, 8)})</dd>
        </dl>
        <p className="live-note">최근 30분간의 온습도를 사용합니다. 이후 환기나 분무에 따라 실제 습도가 달라질 수 있습니다.</p>
        <Notice>
          <strong>{ready.decision.state === "review" ? "분무 검토" : ready.decision.state === "hold" ? "분무 보류" : "분무 판단 불가"}</strong>
          {ready.decision.reason === "unverified_uncertainty" && " — 예측 오차 범위와 표면의 물기를 확인할 수 없습니다."}
        </Notice>
      </> : <>
        <p className="live-note">마지막 측정 {cage.sampledAt ? dateTime(cage.sampledAt) + " KST" : "미수신"}</p>
        <button onClick={onManagement}>사육장 정보</button>
      </>}
      <p className="live-note">예측으로 펌프를 자동 작동시키지 않습니다.</p>
    </Panel>
  </div>;
}

export function EnvironmentInsights(props: Props) {
  const query = useLiveQuery<Forecast>(props.cage.forecastEnabled
    ? `/api/enclosures/${encodeURIComponent(props.cage.id)}/forecast/` : null);
  const expires = query.data?.status === "ready" ? query.data.expires_at : null;
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!expires) return;
    const timer = window.setTimeout(() => setNow(Date.now()), Math.max(0, Date.parse(expires) - Date.now()));
    return () => window.clearTimeout(timer);
  }, [expires]);
  return <ForecastView {...props} query={query} now={Math.max(now, Date.parse(query.updatedAt || "") || 0)} />;
}
