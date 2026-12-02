// County icons: one small picture per 縣市 (web/img/county/<COUNTYCODE>.png, 128 px), shown on the map banners, in the
// panels, in the election advisor and on the 我家那區 card. The label is what the picture shows.
import { esc } from "../format.js";

export const COUNTY_ICON = {
  "09007": "藍眼淚",
  "09020": "菜刀",
  "10002": "三星蔥",
  "10004": "工程師識別證",
  "10005": "苗栗國旗",
  "10007": "肉圓",
  "10008": "游泳圈",
  "10009": "布袋戲偶",
  "10010": "阿里山小火車",
  "10013": "夾腳拖",
  "10014": "池上便當",
  "10015": "王冠麻糬",
  "10016": "仙人掌",
  "10017": "雨傘",
  "10018": "晶片",
  "10020": "火雞肉飯",
  "63000": "天龍國護照",
  "64000": "麥克風",
  "65000": "天燈",
  "66000": "消波塊",
  "67000": "砂糖",
  "68000": "飛機",
};

const BASE = new URL("../../img/county/", import.meta.url).href;
const images = new Map(); // COUNTYCODE → {img, ready}
let onReady = null;

/** Call fn() whenever an icon image has finished loading (the map redraws its banners with it). */
export function onCountyIconLoad(fn) { onReady = fn; }

export const countyIconUrl = (id) => (COUNTY_ICON[String(id)] ? `${BASE}${id}.png` : null);
export const countyIconLabel = (id) => COUNTY_ICON[String(id)] || "";

/** The icon as an <img> html string (empty when the county has none). */
export function countyIconHtml(id, size = 18, cls = "cty-ico") {
  const url = countyIconUrl(id);
  return url ? `<img class="${cls}" src="${url}" width="${size}" height="${size}" alt="" title="${esc(countyIconLabel(id))}" loading="lazy" decoding="async">` : "";
}

/** The loaded image for canvas drawing, or null while it loads (or when there is none); asks for a redraw when it arrives. */
export function countyIconImage(id) {
  const key = String(id);
  const url = countyIconUrl(key);
  if (!url) return null;
  let e = images.get(key);
  if (!e) {
    e = { img: new Image(), ready: false };
    e.img.onload = () => { e.ready = true; onReady?.(); };
    e.img.src = url;
    images.set(key, e);
  }
  return e.ready ? e.img : null;
}

/** Promise of the loaded image (null if the county has none or it fails to load). */
export function loadCountyIcon(id) {
  const url = countyIconUrl(id);
  if (!url) return Promise.resolve(null);
  return new Promise((res) => {
    const img = new Image();
    img.onload = () => res(img);
    img.onerror = () => res(null);
    img.src = url;
  });
}
