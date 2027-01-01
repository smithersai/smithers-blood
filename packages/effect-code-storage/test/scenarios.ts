// Synthetic data only, no endpoint, socket, subprocess or repository access.
const rows = { imports: [], projections: [], packets: [], catalogs: [], transfers: [], media: [], parameters: [] }
// A local recorder stands in for counters. The original reader owns every
// byte count, terminal outcome and acquisition decision.
const Metric = {
  withAttributes: (sink, attributes) => amount => sink(attributes, amount),
  update: (counter, n) => Effect.sync(() => counter(n))
}
const encode = value => Array.from(new TextEncoder().encode(value))
const json = value => [encode(JSON.stringify(value))]
const split = (bytes, at) => [bytes.slice(0, at), [], bytes.slice(at)]
const chunks = input => Stream.fromIterable(input.map(chunk => new Uint8Array(chunk)))
const a = "a".repeat(40)
const b = "b".repeat(64)
const instant = "2024-02-29T23:59:59.123Z"
const author = {author_name:"Jo", author_email:"jo@example.invalid"}
const commit = { sha:a, parent_shas:[b], date:instant, message:"change 🍇", ...author }
const branch = { name:"release", head_sha:a, created_at:instant }
const tag = { name:"v1", sha:b }
const tree = { paths:["a/β"], ref:"main", entries:[{path:"a/β",type:"blob",mode:"100644"}] }

async function observe(operation, answer, requested, maxBytes = 16) {
  const { status=200, contentEncoding, contentLength, contentRange, blobSha, retryAfter } = answer
  const headers = { "content-encoding":contentEncoding, "content-length":contentLength,
    "content-range":contentRange, "x-blob-sha":blobSha, "retry-after":retryAfter }
  let stream = chunks(answer.chunks ?? [])
  if (answer.interrupted) stream = Stream.concat(stream, Stream.fail("cut"))
  const exit = await Effect.runPromiseExit(project(operation, {status,headers,stream}, {cursor:requested,maxBytes}))
  if (Exit.isSuccess(exit)) {
    if (exit.value.bytes) return { ...exit.value, bytes: Array.from(exit.value.bytes) }
    return exit.value
  }
  const failure = Exit.findErrorOption(exit)
  if (Option.isNone(failure)) throw Error("Unexpected defect " + String(exit.cause))
  const error = failure.value
  const { code, retryAfterMillis, size, unknownCode } = error
  return { failure: { operation:error.operation, status:error.status, code, retryAfterMillis, size, unknownCode },
    transient:isTransient(error), message:error.message }
}

async function example(operation, answer, requested?, maxBytes = 16) {
  rows.projections.push({ input:{ operation, answer, requested, maxBytes },
    expected:await observe(operation,answer,requested,maxBytes) })
}
for (const name of ["demo","a/b","test v2","a/🔭","", "/","a//b","../r","x/./z","x/..","r/","%2F"]) {
  for (const defaultBranch of [undefined,"","main"]) {
    for (const github of [undefined,{owner:"sample",name:"repo"}]) {
      const input = { name, defaultBranch, github }
      rows.imports.push({input, expected:{valid:validRepo(name),plan:validRepo(name) ? plan(input) : null}})
    }
  }
}
for (const status of [200,201,202,204]) {
  await example("createRepo",{status, chunks:json({repo_name:"one",extra:true})})
  await example("createRepo",{status, chunks:json({name:"bad"})})
}
for (const [op, page] of Object.entries({
  listFiles:tree, listCommits:{commits:[commit]}, listBranches:{branches:[branch]}, listTags:{tags:[tag]}
})) {
  for (const has_more of [false,true,1,undefined]) {
    for (const next_cursor of [undefined,null,"","prev","more🍎",2]) {
      const bytes = encode(JSON.stringify({...page,has_more,next_cursor,extra:"ignored"}))
      await example(op,{chunks:split(bytes,Math.floor(bytes.length/2))},"prev")
    }
  }
  const bytes = encode(JSON.stringify({...page,has_more:false}))
  for (const broken of [[[255]], [[123]], [], [[91,93]], [bytes,[0]]]) await example(op,{chunks:broken})
  await example(op,{chunks:[bytes],interrupted:true})
  await example(op,{chunks:[[239,187,191],bytes]})
}
for (const sha of [a,b,"0".repeat(64),"0".repeat(40),"a".repeat(39),"f".repeat(41),"A".repeat(40),
    "a".repeat(63),"g".repeat(64),"0".repeat(39)+"1",undefined,42,null]) {
  await example("listBranches",{chunks:json({branches:[{...branch, head_sha:sha}],has_more:false})})
  await example("listCommits",{chunks:json({commits:[{...commit,sha}],has_more:false})})
  await example("listCommits",{chunks:json({commits:[{...commit,parent_shas:[a,sha]}],has_more:false})})
  await example("listTags",{chunks:json({tags:[{...tag,sha}],has_more:false})})
}
for (const day of ["1900-02-29","2000-02-29","2023-02-29","0000-02-29","2024-04-31","2027-01-01","0001-02-02","2022-00-09"]) {
  for (const clock of ["T00:00:00Z","t23:59:59.123456z","T24:00:00Z","T19:37:60Z","T00:00:00+23:59","T00:00:00-24:01","T18:00:00.0+00:00"]) {
    await example("listCommits",{chunks:json({commits:[{...commit,date:day+clock}],has_more:false})})
  }
}
for (const status of [0,301,307,400,403,404,405,408,409,412,413,418,422,429,499,500,501,502,503,504]) {
  for (const [i,code] of [undefined,"unknown_2","repository_thawing","ref_not_found","invalid detail","a".repeat(65),"rate_limited"].entries()) {
    const retryAfter = [undefined," 002 ","122","not a date","Thu, 01 Jan 1970 00:00:04 GMT","0","23"][i]
    await example("listFiles",{status, retryAfter, chunks:json({code,detail:"PRIVATE"})})
  }
}
for (const status of [200,201,204,206]) {
  for (const maxBytes of [0,3,4,5,8]) {
    for (const [i, contentLength] of [undefined,"4","5","03"," 3","0","19","4","4"].entries()) {
      await example("readFile",{status, contentLength, contentEncoding:i===6?"gzip":i===1?" Identity ":undefined,
        contentRange:i===7?"":undefined, chunks:[[255,0],[],[23,44]], blobSha:"opaque", interrupted:i===8},
        undefined,maxBytes)
    }
  }
}
const frame = value => {
  const payload = typeof value === "string" ? encode(value) : value
  return [...encode((payload.length+4).toString(16).padStart(4,"0")), ...payload]
}
const flush = encode("0000")
const service = [...frame("# service=git-upload-pack\n"), ...flush]
async function packet(answer, wanted?) {
  const reader = wanted === undefined ? advertisedHead() : listedRef(wanted)
  const stop = await Effect.runPromise(readPackets(chunks(answer),
    wanted === undefined ? maxAdvertisementBytes : maxRefsBytes, reader.onPacket))
  const read = reader.result()
  const expected = read?._tag === "Found" ? read.value :
    {code:unread(read,stop,200,wanted === undefined ? "empty" : "ref_not_found").code}
  rows.packets.push({input:{chunks:answer,wanted},expected})
}
const branchName = "refs/heads/🪐　α"
const positive = [...service,...frame(a+" HEAD\0multi symref=HEAD:"+branchName+" last\n"),255]
const listing = [...frame(a+" "+branchName+"-other\n"),...frame(b+" "+branchName+" attr\n"),...flush]
for (let i=0;i<=positive.length;i++) await packet(split(positive,i))
for (let i=0;i<=listing.length;i++) await packet(split(listing,i),branchName)
for (const body of [[],flush,encode("0001"),encode("ffff"),encode("000A"),frame([255]),frame(""),
    frame(a+" HEAD\n\n"),frame(a+" refs/heads/x"),frame(a+" HEAD"),frame("0".repeat(40)+" HEAD"),
    frame(b+" HEAD\0symref=HEAD:refs/heads/🪐"),frame(b+" "+branchName+" ")]){
  await packet([...split(service,4),body])
  await packet([body,flush],branchName)
  await packet([body])
}
const names = ["z","🍓","一","a","é","🪐","Ω","\uE000","src/f","b"]
const repo = {defaultBranch:"main", files:Object.fromEntries(names.map(name=>[name,[]])),
  branches:names.map(name=>({...branch,name})), tags:names.map(name=>({...tag,name}))}
for (const [action,operation] of [["/files","listFiles"],["/branches","listBranches"],["/tags","listTags"]]) {
  for (const limit of [1,2,4,10,20]) {
    let cursor
    do {
      const raw = pageOf(action,repo,{limit,cursor})
      const expected = await observe(operation,{chunks:[encode(raw)]},cursor)
      rows.catalogs.push({ input:{operation,names,limit,cursor}, expected })
      cursor = expected.nextCursor
    } while (cursor !== undefined)
  }
}
function reason(exit) {
  if (Exit.isSuccess(exit)) return null
  const failure = Exit.findErrorOption(exit)
  if (Option.isNone(failure)) throw Error("Unexpected stream defect " + String(exit.cause))
  return failure.value
}
for (const mode of ["before","during","after","first"]) {
  for (const interrupted of [true,false]) {
    for (const contentLength of [undefined,"0","3","4"]) {
      for (const data of [[], [[0],[1,2]], [[9],[],[8,7],[6]]]) {
        const answer = {chunks:data,contentLength,interrupted}
        let stream = chunks(data)
        let count = 0, outcome = null, seen = []
        if (interrupted) stream = Stream.concat(stream,Stream.fail("cut"))
        const headers = { "content-length":contentLength }
        const file = fileDownload({headers,stream,release:Effect.void}, {
          context: Effect.runSync(Effect.context()), declared:fileSize(headers), error: code => code,
          bytesRead: (_, n) => { count += n }, transfers: ({outcome:value}) => { outcome = value }
        })
        if (mode === "before") await Effect.runPromise(file.release)
        const body = mode === "first" ? Stream.take(file.stream,1) : file.stream
        const exit = await Effect.runPromiseExit(Stream.runForEach(body,chunk => {
          seen.push(Array.from(chunk))
          return mode === "during" ? file.release : Effect.void
        }))
        await Effect.runPromise(file.release)
        const repeated = await Effect.runPromiseExit(Stream.runDrain(file.stream))
        rows.transfers.push({input:{mode,answer},expected:{
          seen,count,outcome,error:reason(exit),repeated:reason(repeated)
        }})
      }
    }
  }
}
for (const kind of ["advertisement","result"]) {
  for (const status of [0,200,204,302,401,403,404,418,503]) {
    for (const contentType of [undefined,"text/html"," Application/X-Git-Upload-Pack-"+kind+";charset=UTF-8"]) {
      for (const interrupted of [true,false]) {
        const wanted = kind === "advertisement" ? undefined : branchName
        const data = kind === "advertisement" ? positive : listing
        const answer = {status,contentType,interrupted,chunks:split(data,4)}
        let stream = chunks(answer.chunks)
        if (interrupted) stream = Stream.concat(stream,Stream.fail("interrupted"))
        const reply = {status,headers:{"content-type":contentType},stream}
        const exit = await Effect.runPromiseExit(Effect.flatMap(checkMedia(kind,reply), response =>
          wanted === undefined ? headReply(response) : refReply(response,wanted)))
        const error = reason(exit)
        const expected = error ? {status:error.status,code:error.code,message:error.message} : exit.value
        rows.media.push({input:{answer,wanted},expected})
      }
    }
  }
  for (const data of [[],flush,[255,254,253,252]]) {
    const wanted = kind === "advertisement" ? undefined : branchName
    const answer = {status:200,contentType:"application/x-git-upload-pack-"+kind,interrupted:true,chunks:[data]}
    const reply = {status:200,headers:{"content-type":answer.contentType},stream:Stream.concat(chunks([data]),Stream.fail("cut"))}
    const exit = await Effect.runPromiseExit(Effect.flatMap(checkMedia(kind,reply), response =>
      wanted === undefined ? headReply(response) : refReply(response,wanted)))
    const error = reason(exit)
    rows.media.push({input:{answer,wanted},expected:{status:error.status,code:error.code,message:error.message}})
  }
}
for (const operation of ["listFiles","readFile","listCommits","listBranches","listTags"]) {
  for (const namespace of operation === "listTags" ? [undefined] : [undefined,"default","ephemeral"]) {
    for (const recursive of operation === "listFiles" ? [undefined,false,true] : [undefined]) {
      for (const [i,cursor] of [undefined,"","a + b","あ&x=3"].entries()) {
        const options = {namespace, recursive, cursor, limit:[undefined,0,1000,99][i],
          path:i === 0 && operation !== "readFile" ? undefined : i === 1 ? "" : "src/🐚",
          ref:[undefined,"","feature/a","β?x"][i]}
        rows.parameters.push({input:{operation,options},expected:parameters(operation,options)})
      }
    }
  }
}
console.log(JSON.stringify(rows))
