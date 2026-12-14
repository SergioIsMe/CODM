// Auto-Collect Telegram controller. Deploy separately as a Cloudflare Worker.
const REPO = "SergioIsMe/CODM";
const TZ = "Europe/Kyiv";
const WEBHOOK_URL = "https://auto-collect-controller.simuninsergej815.workers.dev/telegram";
export async function webhookKey(env) {
  if(!env.WEBHOOK_SECRET||!env.TELEGRAM_BOT_TOKEN) return "";
  const bytes=new TextEncoder().encode(String(env.TELEGRAM_BOT_TOKEN).trim()+"\n"+String(env.WEBHOOK_SECRET));
  return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),b=>b.toString(16).padStart(2,"0")).join("");
}
const times = ["03:15","06:00","08:30","12:00","18:00","23:00"];
const kb = (...rows) => ({inline_keyboard: rows});
const btn = (text, callback_data) => ({text, callback_data});
const back = [btn("« Назад", "main")];
export const validTime = value => /^(0[3-9]|1[0-9]|2[0-3]):[0-5][0-9]$/.test(value);
export function localClock(date = new Date()) {
  const parts = Object.fromEntries(new Intl.DateTimeFormat("en-GB", {
    timeZone: TZ, year:"numeric", month:"2-digit", day:"2-digit",
    hour:"2-digit", minute:"2-digit", hourCycle:"h23"
  }).formatToParts(date).map(p => [p.type,p.value]));
  return {day: parts.year+"-"+parts.month+"-"+parts.day, time: parts.hour+":"+parts.minute};
}
async function state(env) {
  try { const current=await env.DB.prepare("SELECT * FROM settings WHERE id=1").first(); if(current) return current; } catch { /* initialize on first use */ }
  await env.DB.batch([
    env.DB.prepare("CREATE TABLE IF NOT EXISTS settings (\n  id INTEGER PRIMARY KEY CHECK (id=1),\n  enabled INTEGER NOT NULL DEFAULT 0 CHECK (enabled IN (0,1)),\n  notifications INTEGER NOT NULL DEFAULT 1 CHECK (notifications IN (0,1)),\n  collect_time TEXT NOT NULL DEFAULT '08:30',\n  last_day TEXT,\n  dispatch_status TEXT NOT NULL DEFAULT 'not_started'\n)"),
    env.DB.prepare("INSERT OR IGNORE INTO settings(id) VALUES (1)")
  ]);
  return env.DB.prepare("SELECT * FROM settings WHERE id=1").first();
}
async function telegram(env, method, data) {
  const token=String(env.TELEGRAM_BOT_TOKEN||"").trim();
  if(!/^[0-9]+:[A-Za-z0-9_-]+$/.test(token)) throw new Error("invalid_bot_token");
  const res = await fetch("https://api.telegram.org/bot"+token+"/"+method,{
    method:"POST", headers:{"Content-Type":"application/json"},
    body:JSON.stringify(data), redirect:"manual", signal:AbortSignal.timeout(method==="getUpdates"?Math.max(15000,(Number(data.timeout||0)+5)*1000):15000)
  });
  if(res.status>=300&&res.status<400) throw new Error("telegram_redirect_rejected");
  let out;
  try { out=await res.json(); } catch { throw new Error("telegram_non_json_"+res.status); }
  if (!res.ok || !out.ok) {
    if (method === "editMessageText" && out.description?.includes("message is not modified")) return;
    const status=Number(out.error_code||res.status);
    throw new Error("telegram_http_"+(Number.isInteger(status)&&status>=400&&status<=599?status:"unknown"));
  }
  return out.result;
}
export function menu(s, page="main") {
  if(page==="notify") return {
    text:"🔔 Уведомления\n\n"+(s.notifications?"Включены: результаты и ошибки.":"Выключены: обычные результаты не отправляются."),
    reply_markup:kb([btn(s.notifications?"🔕 Выключить":"🔔 Включить", s.notifications?"notify:0":"notify:1")],back)
  };
  if(page==="time") return {
    text:"🕒 Время напоминания: "+s.collect_time+" (Киев)\n\nВыбери время или отправь ЧЧ:ММ (03:00–23:59). Напоминание отправляется не более одного раза в день.",
    reply_markup:kb(...[0,2,4].map(i=>times.slice(i,i+2).map(t=>btn((t===s.collect_time?"✓ ":"")+t,"time:"+t))),back)
  };
  return {
    text:"🎮 AUTO-COLLECT v2.9\n\nCOD Mobile Global\nРежим: напоминания (автосбор приостановлен)\nРасписание: "+(s.enabled?"🟢 включён":"🔴 выключен")+"\nУведомления: "+(s.notifications?"включены":"выключены")+"\nВремя: "+s.collect_time+" (Киев)\nПоследняя отправка задачи: "+(s.last_day||"—")+"\nСтатус отправки: "+({not_started:"ещё не запускался",pending:"запускается",dispatched:"запуск подтверждён",rejected:"запуск отклонён",unconfirmed:"не подтверждён"}[s.dispatch_status]??"неизвестно"),
    reply_markup:kb([btn(s.enabled?"⏸ Выключить":"▶️ Включить",s.enabled?"enable:0":"enable:1"),btn("🔔 Уведомления","notify")],[btn("🕒 Настройки времени","time")],[btn("🔄 Обновить","main")])
  };
}
export function owner(env, from, chat) {
  return !!from && chat?.type==="private" && String(from.id)===String(env.OWNER_ID) && String(chat.id)===String(env.OWNER_ID);
}
async function handle(env, update) {
  const q=update.callback_query, m=q?.message??update.message;
  if(!owner(env,q?.from??m?.from,m?.chat)) { console.log("AC: owner check rejected"); return; }
  console.log("AC: owner check passed");
  const ack=q?telegram(env,"answerCallbackQuery",{callback_query_id:q.id}).catch(()=>console.log("AC: callback acknowledgement expired or failed")):Promise.resolve();
  let page="main";
  try {
  await state(env);
  if(q) {
    const d=q.data??"";
    if(d==="notify"||d==="time") page=d;
    else if(d==="enable:0"||d==="enable:1") await env.DB.prepare("UPDATE settings SET enabled=? WHERE id=1").bind(d.endsWith("1")?1:0).run();
    else if(d==="notify:0"||d==="notify:1") {
      await env.DB.prepare("UPDATE settings SET notifications=? WHERE id=1").bind(d.endsWith("1")?1:0).run(); page="notify";
    } else if(d.startsWith("time:")&&validTime(d.slice(5))) {
      await env.DB.prepare("UPDATE settings SET collect_time=? WHERE id=1").bind(d.slice(5)).run(); page="time";
    }
  } else if(validTime((m.text??"").trim())) {
    await env.DB.prepare("UPDATE settings SET collect_time=? WHERE id=1").bind(m.text.trim()).run();
    page="time";
  } else if(!/^\/(start|settings|status|help)(?:@\w+)?(?:\s|$)/.test(m.text??"")) return;
  const view=menu(await state(env),page);
  if(q) {
    try { await telegram(env,"editMessageText",{chat_id:m.chat.id,message_id:m.message_id,...view}); }
    catch(err) { if(err.message!=="telegram_http_400") throw err; await telegram(env,"sendMessage",{chat_id:m.chat.id,...view}); }
  } else await telegram(env,"sendMessage",{chat_id:m.chat.id,...view});
  } finally { await ack; }
}
async function dispatch(env) {
  if (!env.GITHUB_TOKEN || !env.OWNER_ID || !env.TELEGRAM_BOT_TOKEN || !env.WEBHOOK_SECRET) return;
  const {day,time}=localClock(), s=await state(env);
  if(!s.enabled || time<s.collect_time || s.last_day===day) return;
  // Atomic reservation: never retry an ambiguous dispatch automatically.
  const reservation=await env.DB.prepare("UPDATE settings SET last_day=?,dispatch_status='pending' WHERE id=1 AND enabled=1 AND collect_time<=? AND (last_day IS NULL OR last_day<>?)").bind(day,time,day).run();
  if(reservation.meta.changes!==1) return;
  let status="unconfirmed";
  try {
    const res=await fetch("https://api.github.com/repos/"+REPO+"/actions/workflows/claim.yml/dispatches",{
      method:"POST",headers:{"Authorization":"Bearer "+env.GITHUB_TOKEN,"Accept":"application/vnd.github+json","User-Agent":"Auto-Collect-Controller","Content-Type":"application/json"},
      body:JSON.stringify({ref:"master",inputs:{telegram_test:"false",notifications_enabled:String(!!s.notifications),controller_dispatch:"true"}}),
      redirect:"manual",signal:AbortSignal.timeout(15000)
    });
    if(res.ok) status="dispatched";
    else status="rejected";
  } catch { /* ambiguity: no automatic retry */ }
  await env.DB.prepare("UPDATE settings SET dispatch_status=? WHERE id=1 AND last_day=?").bind(status,day).run();
  if(status!=="dispatched"&&s.notifications) await telegram(env,"sendMessage",{chat_id:env.OWNER_ID,text:"⚠️ Не удалось подтвердить запуск напоминания. Повторного запроса сегодня не будет."});
}
// Scheduled short polling avoids reliance on a public webhook endpoint.
async function pollTelegram(env) {
  if(!env.DB) { console.error("AC: DB missing"); return; }
  await env.DB.prepare("CREATE TABLE IF NOT EXISTS poll_diagnostics (id INTEGER PRIMARY KEY CHECK(id=1), stage TEXT NOT NULL, result TEXT NOT NULL, updated_at TEXT NOT NULL)").run();
  let stage="configuration";
  const mark=async (name,result="running")=>{
    stage=name;
    await env.DB.prepare("INSERT INTO poll_diagnostics(id,stage,result,updated_at) VALUES(1,?,?,datetime('now')) ON CONFLICT(id) DO UPDATE SET stage=excluded.stage,result=excluded.result,updated_at=excluded.updated_at").bind(name,result).run();
  };
  await mark("configuration");
  if(!env.TELEGRAM_BOT_TOKEN || !/^[1-9][0-9]*$/.test(String(env.OWNER_ID))) {
    await mark("configuration",!env.TELEGRAM_BOT_TOKEN?"missing_bot_token":"invalid_owner_id"); return;
  }
  await env.DB.batch([
    env.DB.prepare("CREATE TABLE IF NOT EXISTS telegram_poll (id INTEGER PRIMARY KEY CHECK(id=1), next_offset INTEGER NOT NULL DEFAULT 0, last_update INTEGER NOT NULL DEFAULT 0, lease_until INTEGER NOT NULL DEFAULT 0, ready INTEGER NOT NULL DEFAULT 0)"),
    env.DB.prepare("INSERT OR IGNORE INTO telegram_poll(id) VALUES (1)")
  ]);
  const now=Math.floor(Date.now()/1000), lease=now+180;
  await mark("lease");
  const lock=await env.DB.prepare("UPDATE telegram_poll SET lease_until=? WHERE id=1 AND lease_until<=?").bind(lease,now).run();
  if(lock.meta.changes!==1) { await mark("lease","busy_or_not_acquired"); return; }
  try {
    await mark("getWebhookInfo");
    const hook=await telegram(env,"getWebhookInfo",{});
    if(hook.url) {
      if(hook.url!==WEBHOOK_URL) { await mark("webhook","external_webhook_preserved"); return; }
      if(Number(hook.pending_update_count)>0 && Number(hook.last_error_date)>now-180) {
        await telegram(env,"deleteWebhook",{drop_pending_updates:false});
        await mark("webhook","fallback_to_polling");
      } else { await mark("webhook","active"); return; }
    }
    const p=await env.DB.prepare("SELECT * FROM telegram_poll WHERE id=1").first();
    if(!p.ready) {
      await mark("getMe");
      const bot=await telegram(env,"getMe",{});
      if(bot.username?.toLowerCase()!=="auto_rewardbot") throw new Error("Wrong bot");
      await mark("getChat");
      const chat=await telegram(env,"getChat",{chat_id:env.OWNER_ID});
      if(chat.type!=="private" || String(chat.id)!==String(env.OWNER_ID)) throw new Error("Wrong chat");
      await mark("settings");
      const settings=await state(env);
      await mark("sendMenu");
      await telegram(env,"sendMessage",{chat_id:env.OWNER_ID,...menu(settings)});
      await env.DB.prepare("UPDATE telegram_poll SET ready=1 WHERE id=1 AND lease_until=?").bind(lease).run();
      console.log("AC: polling activated and menu sent");
    }
    // Long polling receives new updates as soon as Telegram has them.
    // Bound each cron invocation below free-plan request limits; no rapid retries on errors.
    let cursor=now-p.last_update>518400?0:p.next_offset, handled=0, calls=0;
    const deadline=now*1000+55000;
    const reserve=async next=>{
      const saved=await env.DB.prepare("UPDATE telegram_poll SET next_offset=?,last_update=? WHERE id=1 AND lease_until=?").bind(next,Math.floor(Date.now()/1000),lease).run();
      if(saved.meta.changes!==1) throw new Error("Polling lease lost");
    };
    await mark("getUpdates");
    while(Date.now()<deadline && handled<6 && calls<10) {
      const timeout=Math.min(20,Math.max(0,Math.floor((deadline-Date.now())/1000)-2));
      if(timeout<1) break;
      calls++;
      const updates=await telegram(env,"getUpdates",{offset:cursor,limit:100,timeout,allowed_updates:["message","callback_query"]});
      if(!Array.isArray(updates)) throw new Error("Invalid updates");
      const before=cursor;
      for(const u of updates.sort((a,b)=>a.update_id-b.update_id)) {
        if(!Number.isSafeInteger(u.update_id)||u.update_id<cursor) continue;
        const q=u.callback_query,m=q?.message??u.message;
        if(!owner(env,q?.from??m?.from,m?.chat)||(u.message&&Math.floor(Date.now()/1000)-Number(m.date||0)>600)) {
          cursor=u.update_id+1; continue;
        }
        if(handled>=6||Date.now()>=deadline) break;
        // Save offset only after the command succeeds; setting updates are idempotent.
        await handle(env,u);
        cursor=u.update_id+1;
        await reserve(cursor);
        handled++;
      }
      if(cursor>before) await reserve(cursor);
    }
    await mark("getUpdates","ok");
    console.log("AC: polling completed");
  } catch(err) {
    const msg=String(err?.message||"");
    const safe=/^telegram_http_(?:[45][0-9]{2}|unknown)$/.test(msg)?msg:msg==="Wrong bot"?"wrong_bot":msg==="Wrong chat"?"wrong_chat":/^(invalid_bot_token|telegram_redirect_rejected|telegram_non_json_[0-9]{3})$/.test(msg)?msg:err?.name==="TimeoutError"?"network_timeout":err?.name==="TypeError"?"network_or_runtime_type_error":"request_or_runtime_failed";
    await mark(stage,safe);
  } finally {
    await env.DB.prepare("UPDATE telegram_poll SET lease_until=0 WHERE id=1 AND lease_until=?").bind(lease).run();
  }
}

export default {
  async fetch(request,env) {
    const url=new URL(request.url);
    if(request.method==="GET"&&url.pathname==="/health") return new Response("Auto-Collect controller online (v2.9 reminder mode)",{headers:{"Cache-Control":"no-store","Content-Type":"text/plain; charset=utf-8"}});
    if(request.method==="GET"&&url.pathname==="/diagnostic") {
      const headers={"Cache-Control":"no-store","X-Auto-Collect":"v2.2"};
      if(!env.WEBHOOK_SECRET||request.headers.get("X-Telegram-Bot-Api-Secret-Token")!==env.WEBHOOK_SECRET) return new Response("Forbidden",{status:403,headers});
      const result={auth:"ok",owner:String(env.OWNER_ID)===request.headers.get("X-Expected-Owner")?"ok":"mismatch",database:"failed",telegram:"failed"};
      try { if(await state(env)) result.database="ok"; } catch {}
      try { const bot=await telegram(env,"getMe",{}); result.telegram=bot.username?.toLowerCase()==="auto_rewardbot"?"ok":"wrong_bot"; } catch {}
      return Response.json(result,{headers});
    }
    if(request.method!=="POST"||url.pathname!=="/telegram") return new Response("Not found",{status:404});
    const headers={"Cache-Control":"no-store","X-Auto-Collect":"v2.7"};
    const key=await webhookKey(env);
    if(!key||request.headers.get("X-Telegram-Bot-Api-Secret-Token")!==key) return new Response("Forbidden",{status:403,headers});
    try {
      const update=await request.json();
      if(update.probe===true) {
        if(String(update.owner)!==String(env.OWNER_ID)) return new Response("Owner mismatch",{status:409,headers});
        const bot=await telegram(env,"getMe",{});
        if(bot.username?.toLowerCase()!=="auto_rewardbot"||!(await state(env))) return new Response("Unavailable",{status:503,headers});
        return new Response("AC-WEBHOOK-READY",{headers});
      }
      const q=update.callback_query,m=q?.message??update.message;
      if(!owner(env,q?.from??m?.from,m?.chat)||!Number.isSafeInteger(update.update_id)) return new Response("OK",{headers});
      if(update.message&&Math.floor(Date.now()/1000)-Number(m.date||0)>600) return new Response("OK",{headers});
      await env.DB.prepare("CREATE TABLE IF NOT EXISTS webhook_updates (id INTEGER PRIMARY KEY, seen_at INTEGER NOT NULL)").run();
      const reserved=await env.DB.prepare("INSERT OR IGNORE INTO webhook_updates(id,seen_at) VALUES(?,?)").bind(update.update_id,Math.floor(Date.now()/1000)).run();
      if(reserved.meta.changes!==1) return new Response("OK",{headers});
      try { await handle(env,update); }
      catch { await env.DB.prepare("DELETE FROM webhook_updates WHERE id=?").bind(update.update_id).run(); throw new Error("Handler failed"); }
      // Keep the deduplication table bounded; Telegram retains updates for at most 24h.
      await env.DB.prepare("DELETE FROM webhook_updates WHERE seen_at<?").bind(Math.floor(Date.now()/1000)-172800).run();
      return new Response("OK",{headers});
    } catch { return new Response("Temporary error",{status:503,headers}); }
  },
  async scheduled(event,env,ctx) {
    if(event.cron==="* * * * *") ctx.waitUntil(pollTelegram(env).catch(()=>console.error("AC: polling tick failed")));
    else ctx.waitUntil(dispatch(env));
  }
};
