import assert from "node:assert/strict";
import { test } from "node:test";
import { selectionText } from "../src/regulations/templates/amendment-editor.js";

test("convert a browser selection of the second repeated phrase into source character boundaries", () => {
  const source = "Same phrase\r\n😀\rSame phrase";
  const { text, offsets, characters } = selectionText(source);
  const selectionStart = text.lastIndexOf("Same phrase");
  const selectionEnd = selectionStart + "Same phrase".length;
  assert.equal(text, "Same phrase\n😀\nSame phrase");
  assert.equal(offsets[selectionStart], 15);
  assert.equal(offsets[selectionEnd], characters.length);
  assert.equal(characters.slice(offsets[selectionStart], offsets[selectionEnd]).join(""), "Same phrase");
  assert.equal(offsets[text.indexOf("😀") + 1], undefined);
  assert.equal(characters.slice(offsets[text.indexOf("\n")], offsets[text.indexOf("\n") + 1]).join(""), "\r\n");
});
