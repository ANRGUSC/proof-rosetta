// Optional experiment. Pass the absolute path to gpt-tokenizer/src/encoding/o200k_base.ts.
import {readFileSync} from "node:fs"
import {pathToFileURL} from "node:url"
const {encode} = await import(pathToFileURL(process.argv[2]))
const results = {}
for (const line of readFileSync(0, "utf8").trim().split("\n")) {
  const {arm, request, reply} = JSON.parse(line)
  const entry = results[arm] ??= {requests: 0, requestTokens: 0, replyTokens: 0}
  entry.requests++
  entry.requestTokens += encode(request).length
  entry.replyTokens += encode(reply).length
}
console.log(JSON.stringify(results, null, 2))
