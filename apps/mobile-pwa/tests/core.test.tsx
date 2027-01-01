import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import Core from "../components/Core";
import { MOODS, type CoreState, type Emotion } from "../lib/mood";

const EMOTIONS = Object.keys(MOODS) as Emotion[];
const STATES: CoreState[] = ["idle", "thinking", "working", "confirm", "offline"];
const FORBIDDEN = [
  "calm",
  "pleased",
  "amused",
  "focused",
  "curious",
  "concerned",
  "alert",
  "apologetic",
  "Sereno",
  "Satisfecho",
  "Divertido",
  "Concentrado",
  "Curioso",
  "Preocupado",
  "Alerta",
  "Apenado",
];

describe("Core", () => {
  it("renders decorative, text-free SVG with no mood names", () => {
    for (const emotion of [...EMOTIONS, null, "unknown"]) {
      for (const state of STATES) {
        const markup = renderToStaticMarkup(<Core emotion={emotion} state={state} />);
        expect(markup).toContain('aria-hidden="true"');
        expect(markup).not.toMatch(/<text[\s>]/);
        for (const word of FORBIDDEN) {
          expect(markup.toLowerCase()).not.toContain(word.toLowerCase());
        }
      }
    }
  });
});
