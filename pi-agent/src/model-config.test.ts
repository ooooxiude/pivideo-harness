import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { completeSimple, type Model } from "@earendil-works/pi-ai/compat";

test("thinking off explicitly disables SiliconFlow thinking in the actual SDK payload", async () => {
  const config = JSON.parse(await readFile(new URL("../models.example.json", import.meta.url), "utf8"));
  const provider = config.providers["pivideo-siliconflow"];
  const model: Model<"openai-completions"> = {
    ...provider.models[0], api: provider.api, baseUrl: provider.baseUrl,
    provider: "pivideo-siliconflow", cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
  };
  let payload: Record<string, unknown> | undefined;
  await completeSimple(model, { systemPrompt: "Return JSON only.", messages: [{ role: "user", content: "test", timestamp: 0 }] }, {
    apiKey: "test-no-network", reasoning: undefined,
    onPayload: value => {
      payload = value as Record<string, unknown>;
      throw new Error("payload captured; do not send a network request");
    },
  });
  assert.ok(payload);
  assert.equal(payload.enable_thinking, false);
  assert.equal(payload.reasoning_effort, undefined);
  assert.equal((payload.messages as { role: string }[])[0].role, "system");
  assert.equal(payload.max_tokens, 8192);
  assert.equal(payload.max_completion_tokens, undefined);
});
