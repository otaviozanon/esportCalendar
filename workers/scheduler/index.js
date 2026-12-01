// Dispara o workflow de atualizacao do calendario a cada 10min.
// O cron do GitHub nao e confiavel em repos de pouco trafego; este Worker substitui.
const GITHUB_API = "https://api.github.com";

async function dispatch(env) {
  const res = await fetch(
    `${GITHUB_API}/repos/${env.REPO}/actions/workflows/${env.WORKFLOW}/dispatches`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.GITHUB_TOKEN}`,
        Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": "application/json",
        "User-Agent": "esportCalendar-scheduler",
      },
      body: JSON.stringify({ ref: env.REF || "main" }),
    }
  );

  return {
    ok: res.ok,
    status: res.status,
    body: res.status === 204 ? "" : await res.text(),
  };
}

export default {
  async scheduled(event, env, ctx) {
    ctx.waitUntil(
      dispatch(env).then((result) => {
        if (!result.ok) {
          console.error("dispatch falhou", result.status, result.body);
        }
      })
    );
  },

  // Trigger manual de teste: GET https://<worker>/?key=<MANUAL_KEY>
  async fetch(request, env) {
    const key = new URL(request.url).searchParams.get("key");
    if (!env.MANUAL_KEY || key !== env.MANUAL_KEY) {
      return new Response("forbidden", { status: 403 });
    }

    const result = await dispatch(env);
    return Response.json(result, { status: result.ok ? 200 : 502 });
  },
};
