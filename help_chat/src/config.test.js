import { afterEach, describe, expect, it } from "vitest";
import { getWidgetConfig } from "./config.js";

describe("getWidgetConfig", () => {
  afterEach(() => {
    document.body.replaceChildren();
  });

  it("reads data attributes from the outer help-chat element", () => {
    document.body.innerHTML = `
      <div id="help-chat" data-chat-url="/api/chat-agent/" data-poll-url-template="/api/chat-agent/0/">
        <div id="help-chat-react"></div>
      </div>
    `;

    const config = getWidgetConfig();

    expect(config.chatUrl).toBe("/api/chat-agent/");
    expect(config.pollUrlTemplate).toBe("/api/chat-agent/0/");
  });
});
