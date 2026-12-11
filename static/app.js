const $=id=>document.getElementById(id);
let demo=false, symbol="TSLA", lastQuote=null, lastOrb=null, lastPlan=null;
const fmt=n=>n==null?"—":"$"+Number(n).toFixed(2);
const esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
function demoQ(){return demo?"&demo=1":"";}
async function jget(url){const r=await fetch(url);const t=await r.json();if(!r.ok)throw new Error(t.error||("HTTP "+r.status));return t;}
async function jpost(url,body){const r=await fetch(url,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});const t=await r.json();if(!r.ok)throw new Error(t.error||("HTTP "+r.status));return t;}
function setMsg(id,txt,cls){const e=$(id);if(e){e.textContent=txt||"";e.className=cls||"";}}
function showFetched(d){const el=$("fetched");if(el&&d.fetched_at_et)el.textContent="Data fetched: "+d.fetched_at_et+(demo?" • DEMO (real fixture bars, 2026-10-19)":" • live Yahoo, server-side");}

async function loadMarket(){
  try{const d=await jget("/api/market"+(demo?"?demo=1":""));
    const m=d.market||{};
    $("market").innerHTML=`<b>${m.open?"● MARKET OPEN":"● MARKET CLOSED"}</b> — ${esc(m.reason||"")} • ${esc(m.now_new_york||"")} • session 09:30–16:00 ET${m.next_open?` • next open ${esc(m.next_open)}`:""}${m.open?"":` • showing last session's bars + pre-market daily scan below`}`;
    showFetched(d);
  }catch(e){$("market").textContent="Market status unavailable: "+e.message;}
}
async function loadWatchlist(){
  try{const d=await jget("/api/watchlist");
    $("watch").innerHTML=d.watchlist.slice(0,60).map(s=>`<span class="chip${s===symbol?" on":""}" data-s="${s}">${s}</span>`).join("")+`<div class="note">Tap a ticker to load it. Watchlist: ${d.count} liquid names (the scanner says exactly what it scanned).</div>`;
    document.querySelectorAll("#watch .chip").forEach(c=>c.onclick=()=>{symbol=c.dataset.s;$("sym").value=symbol;loadAll();});
  }catch(e){$("watch").textContent="Watchlist failed: "+e.message;}
}
function drawChart(bars,orb){
  const cv=$("chart");const ctx=cv.getContext("2d");
  const W=cv.width=cv.offsetWidth*2,H=cv.height=440;ctx.clearRect(0,0,W,H);
  if(!bars||!bars.length){ctx.fillStyle="#9aa7b4";ctx.font="28px sans-serif";ctx.fillText("No bars",20,40);return;}
  const lo=Math.min(...bars.map(b=>b.low)),hi=Math.max(...bars.map(b=>b.high));
  const pad=(hi-lo)*0.08||1, mn=lo-pad, mx=hi+pad;
  const X=i=>20+i*(W-40)/bars.length, Y=p=>H-20-(p-mn)/(mx-mn)*(H-40);
  ctx.strokeStyle="#39424f";ctx.lineWidth=1;
  if(orb&&orb.high){ctx.strokeStyle="#f59e0b";ctx.setLineDash([8,6]);ctx.beginPath();ctx.moveTo(0,Y(orb.high));ctx.lineTo(W,Y(orb.high));ctx.stroke();ctx.fillStyle="#f59e0b";ctx.font="22px sans-serif";ctx.fillText("OR high "+orb.high.toFixed(2),8,Y(orb.high)-6);
    ctx.strokeStyle="#38bdf8";ctx.beginPath();ctx.moveTo(0,Y(orb.low));ctx.lineTo(W,Y(orb.low));ctx.stroke();ctx.fillStyle="#38bdf8";ctx.fillText("OR low "+orb.low.toFixed(2),8,Y(orb.low)-6);ctx.setLineDash([]);}
  bars.forEach((b,i)=>{const x=X(i),w=Math.max(2,(W-40)/bars.length*0.6);
    ctx.strokeStyle=b.close>=b.open?"#4ade80":"#f87171";ctx.fillStyle=ctx.strokeStyle;ctx.lineWidth=2;
    ctx.beginPath();ctx.moveTo(x,Y(b.high));ctx.lineTo(x,Y(b.low));ctx.stroke();
    ctx.fillRect(x-w/2,Y(Math.max(b.open,b.close)),w,Math.max(2,Math.abs(Y(b.open)-Y(b.close))));});
  ctx.fillStyle="#9aa7b4";ctx.font="20px sans-serif";ctx.fillText(bars[0].time_et+" → "+bars[bars.length-1].time_et+" ET • "+bars.length+" bars",8,H-6);
}
async function loadQuoteChart(){
  setMsg("qerr",""); 
  try{
    const q=await jget(`/api/quote?symbol=${symbol}${demoQ()}`);
    lastQuote=q;
    $("price").textContent=q.price!=null?fmt(q.price):"—";
    $("price").className="big "+(q.change>0?"up":q.change<0?"down":"");
    $("chg").textContent=(q.change!=null?`${q.change>=0?"+":""}${q.change.toFixed(2)} (${q.change_pct}%) vs prev close ${fmt(q.prev_close)}`:"");
    $("qmeta").textContent=`${esc(q.name||symbol)} • ${esc(q.exchange||"")} • day ${fmt(q.day_low)}–${fmt(q.day_high)} • vol ${(q.volume||0).toLocaleString()} • last bar ${esc(q.last_bar_et||"—")} ET`;
    const c=await jget(`/api/chart?symbol=${symbol}&interval=5m&range=1d${demoQ()}`);
    lastOrb=c.orb&&c.orb.opening_range;
    drawChart(c.bars,c.orb&&c.orb.opening_range);
    $("orbline").innerHTML=c.orb&&c.orb.opening_range?`Opening range 09:30–09:45 ET: high <b>${fmt(c.orb.opening_range.high)}</b> • low <b>${fmt(c.orb.opening_range.low)}</b> • mid <b>${fmt(c.orb.opening_range.mid)}</b>${c.orb.hit?` • <span class="pill trig">BREAKOUT ${esc(c.orb.hit.at)} at ${fmt(c.orb.hit.price)} (+${c.orb.hit.pct_over}%)</span>`:" • no breakout yet"}`:`${esc(c.orb&&c.orb.reason||"Opening range not set yet")}`;
    showFetched(c);
  }catch(e){setMsg("qerr","Quote/chart failed: "+e.message,"err");}
}
async function loadEntry(){
  try{
    const d=await jget(`/api/entry?symbol=${symbol}${demoQ()}`);
    const pill=d.status==="triggered"?"trig":d.status==="expired"?"exp":"wait";
    $("entry").innerHTML=`<span class="pill ${pill}">${esc(d.status||"").toUpperCase()}</span> <b>${esc(d.reason||"")}</b><div class="kv"><span>Opening range</span><span>${d.opening_range?fmt(d.opening_range.high)+" / "+fmt(d.opening_range.low):"—"}</span></div><div class="kv"><span>Level to beat</span><span>${fmt(d.level)}</span></div><div class="kv"><span>Last close</span><span>${d.last?fmt(d.last.close)+" ("+esc(d.last.bar_start)+")":"—"}</span></div>${d.trigger?`<div class="kv"><span>Triggered</span><span>${esc(d.trigger.time)} at ${fmt(d.trigger.price)} (+${d.trigger.pct_over}%)</span></div>`:""}<div class="note">Trigger = first completed 5m bar CLOSING above the range high. A wick above does not count. Entries only 09:45–15:30 ET. Long side only.</div>`;
    if(d.trigger&&d.opening_range){$("e_entry").value=d.trigger.price;$("e_orh").value=d.opening_range.high;$("e_orl").value=d.opening_range.low;}
    showFetched(d);
  }catch(e){$("entry").innerHTML=`<span class="err">Entry failed: ${esc(e.message)}</span>`;}
}
async function scan(mode){
  const btn=mode==="orb"?$("scanOrb"):$("scanDaily");btn.disabled=true;
  setMsg("scanerr","");
  try{
    const d=await jget(`/api/scan?mode=${mode}&limit=150${demoQ()}`);
    const rows=(d.hits||[]).map(h=>`<tr><td><b>${esc(h.symbol)}</b></td><td>${esc((h.setups||[]).join(", "))}</td><td>${h.price!=null?fmt(h.price):""}</td><td>${h.at?esc(h.at):""}</td><td>${h.or_high!=null?fmt(h.or_high)+" / "+fmt(h.or_low):""}</td><td>${h.pct_over!=null?h.pct_over+"%":""}</td></tr>`).join("");
    $("scan").innerHTML=`<div class="mut">Scanned <b>${d.scanned_count}</b> symbols • fetched ${d.counts?.fetched??"—"} • usable/scanned ${d.counts?.scanned??"—"} • hits <b>${(d.hits||[]).length}</b>${d.counts?.unconfirmed?` • ${d.counts.unconfirmed} candidates not confirmed (max-confirm 200)`:""}${d.last_close_date?` • last close ${esc(d.last_close_date)}`:""}</div>${d.note?`<div class="note">${esc(d.note)}</div>`:""}${d.error?`<div class="err">${esc(d.error)}</div>`:""}${rows?`<table><tr><th>Symbol</th><th>Setup</th><th>Price</th><th>At</th><th>OR high/low</th><th>Over</th></tr>${rows}</table>`:"<p class='mut'>No hits — nothing matched a rule in this scan.</p>"}`;
    showFetched(d);
  }catch(e){setMsg("scanerr","Scan failed: "+e.message,"err");}
  btn.disabled=false;
}
async function makePlan(){
  setMsg("planerr","");
  try{
    const body={symbol,entry:parseFloat($("e_entry").value),or_high:parseFloat($("e_orh").value),or_low:parseFloat($("e_orl").value),stop:$("e_stop").value,target:$("e_target").value,demo};
    const d=await jpost("/api/plan",body);lastPlan=d.plan;const p=d.plan;
    $("plan").innerHTML=`<div class="kv"><span>Entry</span><span><b>${fmt(p.entry)}</b></span></div><div class="kv"><span>Stop (${esc(p.stop_label)})</span><span><b>${fmt(p.stop)}</b></span></div><div class="kv"><span>Target (${esc(p.target_label)})</span><span><b>${fmt(p.target)}</b></span></div><div class="kv"><span>Risk / share</span><span>${fmt(p.risk_per_share)}</span></div><div class="kv"><span>Reward : risk</span><span>${p.reward_risk}R</span></div><div class="kv"><span>Flat by</span><span>${esc(p.flat_by)} — no overnight hold</span></div><div class="note">${esc(p.note)}</div>`;
    $("s_entry").value=p.entry;$("s_stop").value=p.stop;$("s_target").value=p.target;
    showFetched(d);
  }catch(e){setMsg("planerr","Plan refused: "+e.message,"err");$("plan").innerHTML="";}
}
async function makeSize(){
  setMsg("sizeerr","");
  try{
    if(!lastPlan){await makePlan();if(!lastPlan)return;}
    const d=await jpost("/api/size",{plan:lastPlan,account_size:parseFloat($("acct").value),max_loss_per_trade:parseFloat($("maxloss").value)});
    const s=d.sizing;
    $("size").innerHTML=s.refusal?`<span class="err">REFUSED: ${esc(s.refusal)}</span>`:`<div class="kv"><span>Shares</span><span><b>${s.qty}</b> (bound by ${esc(s.bound_by)})</span></div><div class="kv"><span>Cost</span><span>${fmt(s.cost)}</span></div><div class="kv"><span>Max loss at stop</span><span>${fmt(s.max_loss)}</span></div><div class="kv"><span>Risk / share</span><span>${fmt(s.risk_per_share)}</span></div><div class="note">Proposal only — nothing was placed. ${esc(d.note)}</div>`;
    showFetched(d);
  }catch(e){setMsg("sizeerr","Sizer failed: "+e.message,"err");}
}
async function makeRisk(){
  setMsg("riskerr","");
  try{
    if(!lastPlan){await makePlan();if(!lastPlan)return;}
    const d=await jpost("/api/risk",{plan:lastPlan,account_size:parseFloat($("acct").value),max_loss_per_trade:parseFloat($("maxloss").value),price:lastQuote?.price});
    const rows=(d.results||[]).map(r=>`<div class="kv"><span>${esc(r.symbol||"")} ${esc(r.side||"")} ${esc(r.qty||r.quantity||"")}</span><span class="${r.verdict==="PASS"?"pass":"block"}">${esc(r.verdict||"")}</span></div>${(r.reasons||[]).map(x=>`<div class="err">• ${esc(x)}</div>`).join("")}${(r.warnings||[]).map(x=>`<div class="note">• ${esc(x)}</div>`).join("")}`).join("");
    $("risk").innerHTML=`<div style="font-size:20px" class="${d.verdict==="PASS"?"pass":"block"}">${esc(d.verdict||"")}</div>${rows||esc(d.reason||"")}<div class="note">${esc(d.note||"")}</div>`;
    showFetched(d);
  }catch(e){setMsg("riskerr","Risk check failed: "+e.message,"err");}
}
async function runTM(){
  setMsg("tmerr","");
  try{
    if(!lastPlan){await makePlan();if(!lastPlan)return;}
    $("tm").innerHTML="Replaying… (2,000 sims from the stock's own recent 5m bars — takes a few seconds)";
    const d=await jpost("/api/timemachine",{symbol,entry:lastPlan.entry,stop:lastPlan.stop,target:lastPlan.target,entry_time:lastPlan.entry_time||"10:15 AM",date:lastPlan.date,or_high:lastPlan.stop&&$("e_orh").value?parseFloat($("e_orh").value):undefined,or_low:lastPlan.stop&&$("e_orl").value?parseFloat($("e_orl").value):undefined,replays:2000,demo});
    $("tm").innerHTML=`<div class="bar"><div style="width:${d.target_first_pct}%;background:#4ade80"></div><div style="width:${d.stop_first_pct}%;background:#f87171"></div><div style="width:${d.still_open_pct}%;background:#64748b"></div></div><div class="legend"><span style="color:#4ade80">■</span> target first ${d.target_first_pct}% &nbsp;<span style="color:#f87171">■</span> stop first ${d.stop_first_pct}% &nbsp;<span style="color:#94a3b8">■</span> still open ${d.still_open_pct}%</div><div class="kv"><span>Replays</span><span>${d.replays} (seed 19)</span></div><div class="kv"><span>Median close</span><span>${fmt(d.median_close)}</span></div><div class="kv"><span>Average outcome</span><span>${d.avg_R}R</span></div><div class="kv"><span>Verdict</span><span>${esc(d.verdict||"")}</span></div>${(d.history&&d.history.triggered!=null)?`<div class="kv"><span>Same setup, real history</span><span>${d.history.triggered} fired • ${d.history.target||0} target • ${d.history.stop||0} stop</span></div>`:""}<div class="note">${esc(d.honest)} ${esc(d.note||"")}</div>`;
    showFetched(d);
  }catch(e){setMsg("tmerr","Time Machine failed: "+e.message,"err");$("tm").innerHTML="";}
}
async function loadAlerts(){
  try{
    const d=await jget("/api/alerts");
    $("alerts").innerHTML=(d.alerts||[]).map(a=>`<div class="kv"><span><b>${esc(a.symbol)}</b> ${esc(a.kind)} ${a.price!=null?fmt(a.price):""}</span><span>${esc(a.status||"")} ${a.last_price!=null?"• last "+fmt(a.last_price):""}</span></div>`).join("")||"<p class='mut'>No alerts yet. Add a stop / target alert below — it rings once when hit. Flat-by-close is 15:55 ET.</p>";
    showFetched(d);
  }catch(e){$("alerts").innerHTML=`<span class="err">Alerts failed: ${esc(e.message)}</span>`;}
}
async function addAlert(){
  const sym=$("a_sym").value.trim().toUpperCase()||symbol, kind=$("a_kind").value, price=parseFloat($("a_price").value);
  if(!price){alert("Price chahiye");return;}
  try{await jpost("/api/alerts",{symbol:sym,kind,price});loadAlerts();}catch(e){alert(e.message);}
}
async function loadNews(){
  try{
    const tickers=[symbol,"SPY","QQQ"].join(",");
    const d=await jget(`/api/news?tickers=${tickers}${demoQ()}`);
    $("news").innerHTML=(d.items||[]).slice(0,12).map(it=>`<div style="padding:6px 0;border-bottom:1px solid #232b36"><b>${esc(it.ticker||"")}</b> — ${esc(it.title||"")}<div class="mut">${esc(it.source||"")} • ${esc(it.time||"")}</div>${it.link?`<a href="${esc(it.link)}" target="_blank" rel="noopener">Read →</a>`:""}</div>`).join("")||"<p class='mut'>No headlines in the last 48h for these tickers.</p>";
    showFetched(d);
  }catch(e){$("news").innerHTML=`<span class="err">News failed: ${esc(e.message)}</span>`;}
}
async function loadAll(){await loadMarket();await loadQuoteChart();await loadEntry();await loadNews();await loadAlerts();}
$("go").onclick=()=>{symbol=$("sym").value.trim().toUpperCase()||"TSLA";loadAll();};
$("sym").addEventListener("keydown",e=>{if(e.key==="Enter")$("go").click();});
$("demoBtn").onclick=()=>{demo=!demo;$("demoBtn").textContent=demo?"DEMO: ON — tap to go LIVE":"DEMO: OFF — tap for demo";$("demoTag").textContent=demo?"DEMO MODE — real fixture bars (TSLA, 2026-10-19), no live data":"LIVE MODE";loadAll();};
$("scanOrb").onclick=()=>scan("orb");
$("scanDaily").onclick=()=>scan("daily");
$("planBtn").onclick=makePlan;
$("sizeBtn").onclick=makeSize;
$("riskBtn").onclick=makeRisk;
$("tmBtn").onclick=runTM;
$("alertBtn").onclick=addAlert;
$("refresh").onclick=loadAll;
loadWatchlist();loadAll();
