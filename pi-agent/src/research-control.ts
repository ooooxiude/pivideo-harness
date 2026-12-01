import { RunCancelled } from "./harness/run-ledger.js";

type Scope = {mediaId:number; userId:number; capability:string; runId:string};
/** Only one check in flight. A lost eligibility check fails closed. */
export class ResearchControl {
  private timer?: ReturnType<typeof setTimeout>;
  private pending?: Promise<void>;
  private closed = false;
  private readonly url: URL;
  constructor(toolUrl:string, private token:string, private scope:Scope,
    private stop:(error:Error)=>void, private interval=5000) {
    this.url = new URL("/internal/pi/ledger/research-control",toolUrl);
    if(this.url.protocol!=="http:" || !["127.0.0.1","localhost"].includes(this.url.hostname)) throw new Error("invalid control origin");
  }
  check(): Promise<void> {
    if(this.closed) return Promise.reject(new Error("research control closed"));
    if(this.pending) return this.pending;
    const request = async () => {
      try {
        const res = await fetch(this.url,{method:"POST",redirect:"error",signal:AbortSignal.timeout(5000),
          headers:{"content-type":"application/json","x-agent-service-token":this.token},body:JSON.stringify(this.scope)});
        if(!res.ok) throw new Error(`research control HTTP ${res.status}`);
        const data = await res.json() as {code?:number;data?:{status?:string}};
        if(data.code!==0) throw new Error("research control acknowledgement invalid");
        if(data.data?.status==="STOP_REQUESTED") throw new RunCancelled();
        if(data.data?.status!=="RUNNING") throw new Error("research execution ineligible");
      } catch(error) {
        const failure = error instanceof Error ? error : new Error("research control failed");
        if(!this.closed) this.stop(failure);
        throw failure;
      }
    };
    this.pending = request().finally(()=>{this.pending=undefined;});
    return this.pending;
  }
  start(): void {
    if(this.closed) return;
    this.timer=setTimeout(()=>{void this.check().then(()=>this.start()).catch(()=>{});},this.interval);
    this.timer.unref?.();
  }
  async close(): Promise<void> {
    this.closed=true; clearTimeout(this.timer);
    await this.pending?.catch(()=>{});
  }
}
