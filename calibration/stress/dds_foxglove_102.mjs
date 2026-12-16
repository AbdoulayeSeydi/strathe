// stress/dds_foxglove_102.mjs -- the messages of dds_cyclone_102.py read by Foxglove's decoder (#102): a third opinion.
//   npm install @foxglove/omgidl-parser@1.2.2 @foxglove/omgidl-serialization@1.2.5   (in a folder of its own, NODE_DIR)
//   node stress/dds_foxglove_102.mjs NODE_DIR TYPES.json OUT.json
// Every value is written with its kind and as text, so that big integers, -0 and infinities survive JSON.
import { createRequire } from "module";
import fs from "fs";
const [, , dir, inp, out] = process.argv;
const req = createRequire(dir + "/x.js");
const { parseIDL } = req("@foxglove/omgidl-parser");
const { MessageReader } = req("@foxglove/omgidl-serialization");
const tag = (v) =>
  v === undefined || v === null ? null
  : typeof v === "bigint" ? ["n", v.toString()]
  : typeof v === "number" ? ["n", Object.is(v, -0) ? "-0.0" : String(v).replace("Infinity", "inf")]
  : typeof v === "string" ? ["s", v]
  : typeof v === "boolean" ? ["b", v]
  : ArrayBuffer.isView(v) || Array.isArray(v) ? ["l", Array.from(v, tag)]
  : ["d", Object.fromEntries(Object.entries(v).map(([k, x]) => [k, tag(x)]))];
const rows = JSON.parse(fs.readFileSync(inp, "utf8").replace(/-?\bInfinity\b/g, "null")).rows.map((r) => {
  let reader;
  try {
    reader = new MessageReader(r.type, parseIDL(r.idl));
  } catch (e) {
    return { error: String(e).slice(0, 200) };
  }
  return { messages: r.messages.map(([hex]) => {
    try { return { v: tag(reader.readMessage(Buffer.from(hex, "hex"))) }; }
    catch (e) { return { error: String(e).slice(0, 200) }; }
  }) };
});
fs.writeFileSync(out, JSON.stringify(rows));
