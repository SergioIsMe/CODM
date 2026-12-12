import { expect, test } from "bun:test";
import { allowedClaimUrl, pickFreebie } from "./index";

const reward = { skuId: "test", name: "Daily gift", status: "ACTIVE",
  buyUrl: "https://store.callofdutymobile.com/claim",
  remaining: 1, limit: 1, refreshRate: 86400, refreshAtUnix: null };

test("at most one eligible daily gift", () => {
  expect(pickFreebie([reward, {...reward, skuId: "second"}])).toEqual([reward]);
});
test("reject expired, unavailable, and non-daily gifts", () => {
  for (const item of [{...reward, status:"INACTIVE"}, {...reward, remaining:0},
    {...reward, remaining:null}, {...reward, limit:2}, {...reward, refreshRate:null}]) {
    expect(pickFreebie([item])).toEqual([]);
  }
});
test("reject non-store destinations, insecure protocol and redirects via foreign URL", () => {
  for (const url of ["https://example.com/claim","https://store.callofdutymobile.com.evil.example/claim",
    "http://store.callofdutymobile.com/claim","https://store.callofdutymobile.com@evil.example/claim",
    "https://store.callofdutymobile.com/pay","https://store.callofdutymobile.com:8443/claim"]) {
    expect(allowedClaimUrl(url)).toBe(false);
    expect(pickFreebie([{...reward, buyUrl:url}])).toEqual([]);
  }
  expect(allowedClaimUrl(reward.buyUrl)).toBe(true);
});
