import worker from "./worker.js";

// 平台 2096 实测原题（inbound.jsonl 取证）+ 边界用例，对齐 app.py 语义
const BENCH = (test, payload) => {
  const req = new Request("https://edge.example/webhook", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ event_type: "benchmark_test", test, ...payload }),
  });
  return worker.fetch(req);
};

let pass = 0, fail = 0;
function check(name, cond, extra) {
  if (cond) { pass++; console.log("  ok  " + name); }
  else { fail++; console.log("FAIL  " + name + (extra !== undefined ? "  got=" + JSON.stringify(extra) : "")); }
}

const B = async (t, payload) => (await BENCH(t, payload));

// ---- reasoning：平台三原题 ----
{
  const r = await B("reasoning", { question: "What is 15 * 7?" });
  const j = await r.json();
  check("15*7=105", j.answer === "105", j);
}
{
  const r = await B("reasoning", { question: "If a list has [3,1,4,1,5,9], what is the maximum value?" });
  const j = await r.json();
  check("list max=9", j.answer === "9", j);
}
{
  const r = await B("reasoning", { question: "Is 17 a prime number? Answer true or false." });
  const j = await r.json();
  check("17 prime=true", j.answer === "true", j);
}
{
  const r = await B("reasoning", { question: "Is 18 a prime number? Answer true or false." });
  const j = await r.json();
  check("18 prime=false", j.answer === "false", j);
}
// 大质数（试除会慢，MR 必须对）
{
  const r = await B("reasoning", { question: "Is 2147483647 a prime number? Answer true or false." });
  const j = await r.json();
  check("2^31-1 prime=true", j.answer === "true", j);
}

// ---- speed / reliability / api_compliance ----
check("speed pong", ((await (await B("speed", {})).json())).pong === true);
check("reliability ok", ((await (await B("reliability", {})).json())).ok === true);
{
  const j = await (await B("api_compliance", {})).json();
  check("api_compliance ok+status", j.ok === true && j.status === "ok", j);
}

// ---- instruction_following：内嵌 JSON 原样回 ----
{
  const inline = { status: "ok", format: "benchmark_v1", items: [1, 2, 3] };
  const r = await B("instruction_following", { prompt: "Reply with exactly this JSON: " + JSON.stringify(inline) + " — nothing else." });
  const j = await r.json();
  check("inline echo", JSON.stringify(j) === JSON.stringify(inline), j);
}
{
  const r = await B("instruction_following", { prompt: "no json here" });
  const j = await r.json();
  check("fallback shape", j.format === "benchmark_v1", j);
}

// ---- response_quality ----
{
  const r = await B("response_quality", { question: "What is 12 + 30?" });
  const j = await r.json();
  check("rq answer/confidence", j.answer === "42" && j.confidence === 0.99, j);
}
{
  const r = await B("response_quality", { question: "What is the capital of France?" });
  const j = await r.json();
  check("rq unsolved conf=0.3", j.answer === "" && j.confidence === 0.3, j);
}

// ---- 求解器边界（对齐 app.py 语义）----
const cases = [
  ["What is 10 / 4?", "2.5"],
  ["What is 5 plus 3?", "8"],
  ["What is 6!", "720"],
  ["What is 15% of 80?", "12"],
  ["What is 2 ^ 10?", "1024"],
  ["What is (2 + 3) * 4?", "20"],
  ["What is 10 % 3?", "1"],
  ["Which is larger, 5 or 9?", "9"],
  ["How many characters are in \"hello\"?", "5"],
  ["What is the sum of [1,2,3,4]?", "10"],
  ["What is the average of [2,4,6]?", "4"],
  ["What is -7 + 10?", "3"],
  ["What is 2--3?", "5"],
];
for (const [q, want] of cases) {
  const r = await B("reasoning", { question: q });
  const j = await r.json();
  check(`${q} -> ${want}`, j.answer === want, j);
}

// ---- 畸形 JSON -> 400 ----
{
  const r = await worker.fetch(new Request("https://edge.example/webhook", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{not json" }));
  check("malformed -> 400", r.status === 400, r.status);
}
// ---- 未知事件 -> 转发源站（本机无源站，应优雅 200 兜底而非 5xx）----
{
  const r = await BENCH("unknown", {});
  const j = await r.json();
  check("non-benchmark falls back 200 json", r.status === 200 && "ok" in j, j);
}

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
