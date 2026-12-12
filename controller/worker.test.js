import { test, expect } from "bun:test";
import { validTime, localClock, menu, owner } from "./worker.js";

test("accepts only times within the reward day", () => {
  for(const t of ["03:00","08:30","23:59"]) expect(validTime(t)).toBe(true);
  for(const t of ["02:59","24:00","08:60","8:30","08:30x",""]) expect(validTime(t)).toBe(false);
});
test("uses Kyiv local date and time", () => {
  expect(localClock(new Date("2026-12-13T06:30:00Z"))).toEqual({day:"2026-12-13",time:"08:30"});
  expect(localClock(new Date("2026-12-13T23:30:00Z"))).toEqual({day:"2026-12-14",time:"01:30"});
});
test("only configured private owner may control settings", () => {
  const env={OWNER_ID:"123"};
  expect(owner(env,{id:123},{id:123,type:"private"})).toBe(true);
  expect(owner(env,{id:456},{id:123,type:"private"})).toBe(false);
  expect(owner(env,{id:123},{id:123,type:"group"})).toBe(false);
  expect(owner(env,null,undefined)).toBe(false);
});
test("menu explicitly toggles collection and notifications", () => {
  const s={enabled:0,notifications:1,collect_time:"08:30",last_day:null,dispatch_status:"not_started"};
  expect(menu(s).reply_markup.inline_keyboard[0][0].callback_data).toBe("enable:1");
  expect(menu({...s,enabled:1}).reply_markup.inline_keyboard[0][0].callback_data).toBe("enable:0");
  expect(menu(s,"notify").reply_markup.inline_keyboard[0][0].callback_data).toBe("notify:0");
  expect(menu(s,"time").reply_markup.inline_keyboard.flat().some(x=>x.callback_data==="time:08:30")).toBe(true);
});
