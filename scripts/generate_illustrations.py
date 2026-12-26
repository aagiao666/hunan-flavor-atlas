# -*- coding: utf-8 -*-
"""生成 13 张本地 SVG 美食插图（无外部依赖、可离线显示）。

课程原型不使用平台图片或外部 CDN，插图均为程序化绘制的装饰性示意图，
不代表真实菜品照片。重新生成：python scripts/generate_illustrations.py
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "web" / "assets" / "foods"

COMMON_DEFS = """
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#fbf1df"/>
      <stop offset="0.55" stop-color="#f3dfc2"/>
      <stop offset="1" stop-color="#e6c8a0"/>
    </linearGradient>
    <linearGradient id="plate" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#fffaf0"/>
      <stop offset="1" stop-color="#ead8bf"/>
    </linearGradient>
    <linearGradient id="soup" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#e9a24d"/>
      <stop offset="1" stop-color="#b6542c"/>
    </linearGradient>
    <radialGradient id="glow" cx="0.5" cy="0.4" r="0.6">
      <stop offset="0" stop-color="#fff6e3" stop-opacity="0.95"/>
      <stop offset="1" stop-color="#f2d7b0" stop-opacity="0"/>
    </radialGradient>
    <filter id="shadow" x="-20%" y="-20%" width="140%" height="140%">
      <feDropShadow dx="0" dy="12" stdDeviation="12" flood-color="#5a3a1e" flood-opacity="0.22"/>
    </filter>
    <filter id="soft" x="-30%" y="-30%" width="160%" height="160%">
      <feDropShadow dx="0" dy="5" stdDeviation="5" flood-color="#5a3a1e" flood-opacity="0.18"/>
    </filter>
  </defs>
  <rect width="800" height="500" fill="url(#bg)"/>
  <circle cx="650" cy="80" r="180" fill="#e7c594" opacity="0.28"/>
  <circle cx="90" cy="430" r="140" fill="#d9b384" opacity="0.18"/>
  <path d="M0 438 Q200 392 400 438 T800 424 L800 500 L0 500Z" fill="#cfa574" opacity="0.22"/>
  <path d="M24 26 H776 V474 H24 Z" fill="none" stroke="#b9996e" stroke-opacity="0.34" stroke-width="1.2"/>
  <path d="M24 46 H46 V24 M754 24 H776 V46 M24 454 H46 V476 M754 476 H776 V454" fill="none" stroke="#a63d2f" stroke-opacity="0.36" stroke-width="1.5"/>
"""

def plate(cx=400, cy=312, rx=252):
    return f"""
  <g filter="url(#shadow)">
    <ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="128" fill="url(#plate)"/>
    <ellipse cx="{cx}" cy="{cy - 4}" rx="{rx - 34}" ry="100" fill="#fbf1df"/>
    <ellipse cx="{cx}" cy="{cy - 8}" rx="{rx - 58}" ry="82" fill="#f7ead4" stroke="#dcbf95" stroke-width="1.2"/>
  </g>
"""

def bowl(cx=400, rim_y=242, bottom_y=426, half_w=168, fill="url(#soup)"):
    return f"""
  <g filter="url(#shadow)">
    <path d="M{cx-half_w} {rim_y} Q{cx-half_w-8} {bottom_y} {cx} {bottom_y+6} Q{cx+half_w+8} {bottom_y} {cx+half_w} {rim_y} Z" fill="#f6ead6"/>
    <ellipse cx="{cx}" cy="{rim_y}" rx="{half_w}" ry="48" fill="#fff9ee"/>
    <ellipse cx="{cx}" cy="{rim_y+6}" rx="{half_w-22}" ry="34" fill="{fill}"/>
    <path d="M{cx-half_w+10} {rim_y+58} Q{cx} {rim_y+132} {cx+half_w-10} {rim_y+58}" fill="none" stroke="#b24a37" stroke-width="5" stroke-opacity="0.65"/>
    <path d="M{cx-half_w+26} {rim_y+82} Q{cx} {rim_y+144} {cx+half_w-26} {rim_y+82}" fill="none" stroke="#b24a37" stroke-width="2.5" stroke-opacity="0.45"/>
  </g>
"""

def steam(xs=(300, 400, 500), y=150):
    out = []
    for i, x in enumerate(xs):
        out.append(
            f'<path d="M{x} {y+28} C{x-22} {y-8} {x+24} {y-34} {x+2} {y-76}" fill="none" stroke="#fffaf0" stroke-width="8" stroke-linecap="round" opacity="0.55"/>'
        )
    return "".join(out)

def frame(seal_color="#a63d2f", caption=""):
    return f"""
  <g transform="translate(48,40)">
    <rect width="64" height="64" rx="12" fill="{seal_color}"/>
    <text x="32" y="46" text-anchor="middle" font-family="STSong, Songti SC, SimSun, serif" font-size="38" fill="#fff3df">湘</text>
  </g>
  <text x="128" y="66" font-family="STSong, Songti SC, SimSun, serif" font-size="23" letter-spacing="4" fill="#594231">湘味寻踪</text>
  <text x="129" y="88" font-family="Georgia, serif" font-size="10" letter-spacing="3" fill="#9a8063">HUNAN FLAVOR ATLAS</text>
  <text x="752" y="86" text-anchor="end" font-family="STSong, Songti SC, SimSun, serif" font-size="14" letter-spacing="2" fill="#8c6b4c">{caption}</text>
"""

def wrap(defs_extra: str, body: str) -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 500" width="800" height="500" role="img">'
        + COMMON_DEFS
        + defs_extra
        + body
        + "</svg>"
    )


DISHES: dict[str, tuple[str, str, str]] = {}

# 1 臭豆腐 ------------------------------------------------------------------
DISHES["dish-tofu"] = (
    "臭豆腐",
    "长沙 · 外酥里嫩",
    f"""
  {frame(caption="长沙臭豆腐")}
  {plate(cy=318)}
  {steam((330, 420), 168)}
  <g filter="url(#soft)">
    <g transform="rotate(-8 330 300)"><rect x="282" y="250" width="94" height="88" rx="14" fill="#3d302a"/><rect x="294" y="262" width="70" height="18" rx="8" fill="#5b473c"/><circle cx="310" cy="306" r="4" fill="#2b2420"/><circle cx="345" cy="296" r="3.4" fill="#2b2420"/></g>
    <g transform="rotate(6 440 292)"><rect x="390" y="244" width="98" height="92" rx="14" fill="#47372f"/><rect x="402" y="256" width="74" height="18" rx="8" fill="#6b5345"/><circle cx="418" cy="304" r="4" fill="#2b2420"/><circle cx="458" cy="294" r="3.4" fill="#2b2420"/></g>
    <g transform="rotate(-2 400 356)"><rect x="348" y="314" width="102" height="84" rx="14" fill="#3a2d27"/><rect x="360" y="326" width="78" height="17" rx="8" fill="#5d473b"/><circle cx="378" cy="366" r="4" fill="#2b2420"/><circle cx="420" cy="358" r="3.4" fill="#2b2420"/></g>
    <ellipse cx="322" cy="242" rx="15" ry="6" fill="#c63d2d"/><ellipse cx="482" cy="326" rx="16" ry="6" fill="#c63d2d"/>
    <path d="M356 238 q10 -10 20 0 q-10 8 -20 0" fill="#4d8a45"/><path d="M447 338 q9 -10 18 0 q-9 8 -18 0" fill="#4d8a45"/>
    <path d="M300 352 l40 0 M440 242 l34 0" stroke="#c63d2d" stroke-width="7" stroke-linecap="round"/>
  </g>
  <text x="400" y="474" text-anchor="middle" font-family="STSong, Songti SC, SimSun, serif" font-size="17" fill="#6b5039" letter-spacing="2">外焦里嫩 · 香辣回甘</text>
""",
)

# 2 剁椒鱼头 ----------------------------------------------------------------
DISHES["dish-fishhead"] = (
    "剁椒鱼头",
    "湘菜 · 红亮鲜辣",
    f"""
  {frame(caption="剁椒鱼头")}
  {plate(cy=322, rx=274)}
  {steam((330, 470), 190)}
  <g filter="url(#soft)">
    <path d="M188 318 Q292 182 492 206 Q610 222 654 306 Q622 392 486 408 Q334 428 188 318 Z" fill="#e8c7a0"/>
    <path d="M220 320 Q300 244 430 252 Q534 260 590 314 Q516 368 414 372 Q314 372 220 320 Z" fill="#f2d7b6" opacity="0.82"/>
    <path d="M462 262 Q548 272 594 316 Q552 360 492 370 Q522 326 462 302 Z" fill="#f7e6ce"/>
    <path d="M520 250 Q572 270 604 304" fill="none" stroke="#c79f76" stroke-width="5" stroke-linecap="round"/>
    <circle cx="540" cy="314" r="13" fill="#fff8eb" stroke="#5b3b2a" stroke-width="2.5"/>
    <circle cx="540" cy="314" r="6" fill="#3d2b22"/>
    <path d="M602 306 Q637 310 650 324 M602 312 Q640 330 630 342" fill="none" stroke="#8f5c42" stroke-width="4" stroke-linecap="round"/>
    <path d="M270 286 Q380 260 510 280 Q556 288 570 312 Q472 302 350 320 Q300 314 270 286 Z" fill="#c0392b"/>
    <g fill="#e25a3c">
      <ellipse cx="322" cy="290" rx="21" ry="8" transform="rotate(-12 322 290)"/>
      <ellipse cx="378" cy="278" rx="23" ry="8" transform="rotate(-5 378 278)"/>
      <ellipse cx="438" cy="280" rx="22" ry="8" transform="rotate(4 438 280)"/>
      <ellipse cx="496" cy="292" rx="21" ry="8" transform="rotate(10 496 292)"/>
    </g>
    <g stroke="#4f8a46" stroke-width="6" stroke-linecap="round">
      <path d="M330 314 l26 -10"/><path d="M402 306 l30 -8"/><path d="M470 314 l26 -6"/><path d="M318 344 l30 -4"/>
    </g>
    <path d="M240 344 Q320 386 420 390" fill="none" stroke="#b24837" stroke-width="3" opacity="0.5"/>
  </g>
  <text x="400" y="478" text-anchor="middle" font-family="STSong, Songti SC, SimSun, serif" font-size="17" fill="#6b5039" letter-spacing="2">红剁椒 · 蒸出湖湘鲜辣</text>
""",
)

# 3 米粉 --------------------------------------------------------------------
DISHES["dish-noodle"] = (
    "米粉",
    "一碗 · 嗦粉日常",
    f"""
  {frame(caption="湖南米粉")}
  {steam((330, 410, 480), 126)}
  {bowl(half_w=188, rim_y=236, bottom_y=430)}
  <g fill="none" stroke="#f6e3bd" stroke-linecap="round" opacity="0.98">
    <path d="M262 268 C330 214 460 232 520 276" stroke-width="9"/>
    <path d="M250 282 C336 232 436 250 540 292" stroke-width="8"/>
    <path d="M272 294 C352 250 438 262 528 304" stroke-width="9"/>
    <path d="M280 306 C360 266 452 278 514 316" stroke-width="8"/>
  </g>
  <g fill="none" stroke="#e9b75f" stroke-width="4" opacity="0.85">
    <path d="M284 258 C344 218 450 226 508 270"/><path d="M260 300 C350 260 454 272 534 310"/>
  </g>
  <g filter="url(#soft)">
    <ellipse cx="342" cy="286" rx="44" ry="30" fill="#fffaf0"/>
    <ellipse cx="344" cy="284" rx="19" ry="14" fill="#e8a326"/>
    <path d="M408 254 q38 -32 76 -6 q-18 28 -72 24 q-10 -9 -4 -18" fill="#9c3c2f"/>
    <g fill="#4d8a45">
      <rect x="430" y="276" width="19" height="6" rx="3" transform="rotate(22 430 276)"/>
      <rect x="466" y="266" width="20" height="6" rx="3" transform="rotate(-18 466 266)"/>
      <rect x="376" y="306" width="22" height="6" rx="3" transform="rotate(-8 376 306)"/>
    </g>
    <path d="M520 214 L648 140" stroke="#8a5a3a" stroke-width="9" stroke-linecap="round"/>
    <path d="M540 224 L662 156" stroke="#a8734c" stroke-width="8" stroke-linecap="round"/>
  </g>
  <path d="M250 360 Q400 416 550 356" fill="none" stroke="#b24a37" stroke-width="5" opacity="0.6"/>
  <text x="400" y="478" text-anchor="middle" font-family="STSong, Songti SC, SimSun, serif" font-size="17" fill="#6b5039" letter-spacing="2">早上一碗粉 · 一天都踏实</text>
""",
)

# 4 湘菜小炒/农家土菜 -------------------------------------------------------
DISHES["dish-pot"] = (
    "湘菜小炒",
    "锅气 · 下饭",
    f"""
  {frame(caption="湘菜小炒")}
  {steam((330, 410, 490), 142)}
  <g filter="url(#shadow)">
    <path d="M206 252 Q206 428 400 436 Q594 428 594 252 Z" fill="#38332f"/>
    <ellipse cx="400" cy="250" rx="196" ry="58" fill="#4b433c"/>
    <ellipse cx="400" cy="252" rx="178" ry="47" fill="#c53d2e"/>
    <path d="M188 286 Q148 318 198 342" fill="none" stroke="#3a3430" stroke-width="16" stroke-linecap="round"/>
    <path d="M612 286 Q652 318 602 342" fill="none" stroke="#3a3430" stroke-width="16" stroke-linecap="round"/>
    <ellipse cx="400" cy="454" rx="128" ry="17" fill="#6a4d36" opacity="0.25"/>
  </g>
  <g filter="url(#soft)">
    <g fill="#a94c30">
      <path d="M272 238 q32 -28 68 -5 q-4 30 -38 30 q-26 0 -30 -25" />
      <path d="M382 224 q36 -24 66 0 q0 28 -34 28 q-30 -2 -32 -28" />
      <path d="M478 244 q30 -22 58 2 q-6 26 -36 24 q-22 -2 -22 -26" />
      <path d="M336 270 q28 -18 58 3 q-4 24 -34 22 q-24 -2 -24 -25" />
      <path d="M428 268 q28 -18 54 4 q-6 22 -30 20 q-24 0 -24 -24" />
    </g>
    <g fill="#5a8f43">
      <ellipse cx="302" cy="218" rx="26" ry="8" transform="rotate(-22 302 218)"/>
      <ellipse cx="402" cy="204" rx="28" ry="8" transform="rotate(8 402 204)"/>
      <ellipse cx="492" cy="226" rx="25" ry="8" transform="rotate(24 492 226)"/>
      <ellipse cx="470" cy="286" rx="22" ry="7" transform="rotate(-12 470 286)"/>
    </g>
    <g fill="#e34a31">
      <ellipse cx="352" cy="218" rx="17" ry="7" transform="rotate(24 352 218)"/>
      <ellipse cx="442" cy="238" rx="18" ry="7" transform="rotate(-28 442 238)"/>
      <ellipse cx="290" cy="266" rx="16" ry="7" transform="rotate(-34 290 266)"/>
    </g>
    <g fill="#f3d999" opacity="0.9">
      <circle cx="326" cy="256" r="3"/><circle cx="384" cy="246" r="3"/><circle cx="460" cy="254" r="3"/><circle cx="508" cy="270" r="3"/><circle cx="400" cy="282" r="3"/>
    </g>
  </g>
  <text x="400" y="478" text-anchor="middle" font-family="STSong, Songti SC, SimSun, serif" font-size="17" fill="#6b5039" letter-spacing="2">猛火快炒 · 锅气是灵魂</text>
""",
)

# 5 茶饮/擂茶 ---------------------------------------------------------------
DISHES["dish-tea"] = (
    "茶饮",
    "茶香 · 慢饮",
    f"""
  {frame(caption="湖南茶饮")}
  {steam((356, 470), 190)}
  <g filter="url(#shadow)">
    <ellipse cx="414" cy="386" rx="226" ry="46" fill="#e9d6b8" opacity="0.7"/>
    <path d="M254 292 Q210 278 212 236 Q214 194 258 184 Q302 174 304 224 Q304 286 272 296 Z" fill="#7e9a78"/>
    <path d="M252 214 Q238 196 250 174" fill="none" stroke="#e6efe0" stroke-width="9" stroke-linecap="round" opacity="0.8"/>
    <path d="M300 222 Q356 200 428 216 Q470 228 486 268 Q440 286 386 268 Q352 250 300 248 Z" fill="#8ca786"/>
    <circle cx="462" cy="232" r="34" fill="#96b08e"/>
    <path d="M398 180 Q412 152 438 170" fill="none" stroke="#7e9a78" stroke-width="12" stroke-linecap="round"/>
    <rect x="168" y="292" width="320" height="20" rx="10" fill="#6e8b6b"/>
    <ellipse cx="328" cy="292" rx="138" ry="24" fill="#cfdfc4"/>
    <path d="M262 292 Q268 390 330 392 Q392 390 398 292 Z" fill="#f6ead6"/>
    <ellipse cx="330" cy="293" rx="67" ry="19" fill="#b7cd9f"/>
    <ellipse cx="330" cy="291" rx="48" ry="12" fill="#8fad78"/>
    <path d="M484 314 Q536 324 566 360" fill="none" stroke="#8ca786" stroke-width="5" stroke-linecap="round" opacity="0.6"/>
  </g>
  <g filter="url(#soft)">
    <path d="M552 286 Q568 292 584 286 L584 364 Q570 374 552 364 Z" fill="#fbf3e5"/>
    <path d="M576 296 Q602 304 590 330 Q582 344 575 340" fill="none" stroke="#fbf3e5" stroke-width="8" stroke-linecap="round"/>
    <ellipse cx="568" cy="287" rx="16" ry="6" fill="#b7cd9f"/>
    <ellipse cx="568" cy="368" rx="24" ry="6" fill="#d9c3a3"/>
    <path d="M598 378 q42 -20 76 2" fill="none" stroke="#7e9a78" stroke-width="6" stroke-linecap="round" opacity="0.8"/>
  </g>
  <text x="400" y="478" text-anchor="middle" font-family="STSong, Songti SC, SimSun, serif" font-size="17" fill="#6b5039" letter-spacing="2">一碗擂茶 · 半日山风</text>
""",
)

# 6 烧烤 --------------------------------------------------------------------
DISHES["dish-skewer"] = (
    "烧烤",
    "炭火 · 夜宵",
    f"""
  {frame(caption="夜宵烧烤")}
  {steam((310, 430), 160)}
  <g filter="url(#shadow)">
    <rect x="144" y="330" width="512" height="78" rx="24" fill="#603e2c"/>
    <rect x="166" y="342" width="468" height="16" rx="8" fill="#8a5c40"/>
    <g stroke="#d7b184" stroke-width="7" stroke-linecap="round">
      <path d="M242 182 L334 368"/><path d="M336 168 L420 366"/><path d="M438 174 L510 362"/><path d="M534 188 L598 360"/>
    </g>
    <g fill="#a94c30" filter="url(#soft)">
      <rect x="262" y="204" width="46" height="34" rx="10" transform="rotate(17 262 204)"/>
      <rect x="282" y="262" width="46" height="34" rx="10" transform="rotate(17 282 262)"/>
      <rect x="356" y="192" width="46" height="34" rx="10" transform="rotate(16 356 192)"/>
      <rect x="374" y="250" width="46" height="34" rx="10" transform="rotate(16 374 250)"/>
      <rect x="454" y="196" width="44" height="32" rx="10" transform="rotate(15 454 196)"/>
      <rect x="470" y="252" width="44" height="32" rx="10" transform="rotate(15 470 252)"/>
      <rect x="546" y="208" width="44" height="32" rx="10" transform="rotate(14 546 208)"/>
    </g>
    <g fill="#e6b548">
      <rect x="268" y="242" width="38" height="26" rx="9" transform="rotate(17 268 242)"/>
      <rect x="362" y="228" width="38" height="26" rx="9" transform="rotate(16 362 228)"/>
      <rect x="458" y="232" width="36" height="25" rx="9" transform="rotate(15 458 232)"/>
    </g>
    <g fill="#5c8d45">
      <circle cx="316" cy="316" r="8"/><circle cx="410" cy="304" r="8"/><circle cx="502" cy="310" r="8"/>
    </g>
    <g fill="#f6e2ae" opacity="0.9">
      <circle cx="286" cy="218" r="3"/><circle cx="378" cy="204" r="3"/><circle cx="480" cy="210" r="3"/><circle cx="566" cy="222" r="3"/>
    </g>
    <g fill="#e34a31">
      <ellipse cx="332" cy="292" rx="18" ry="7" transform="rotate(17 332 292)"/>
      <ellipse cx="424" cy="274" rx="17" ry="7" transform="rotate(16 424 274)"/>
      <ellipse cx="518" cy="290" rx="17" ry="7" transform="rotate(15 518 290)"/>
    </g>
  </g>
  <text x="400" y="478" text-anchor="middle" font-family="STSong, Songti SC, SimSun, serif" font-size="17" fill="#6b5039" letter-spacing="2">炭火一响 · 长沙夜未央</text>
""",
)

# 7 酱板鸭/卤鸭 -------------------------------------------------------------
DISHES["dish-duck"] = (
    "酱板鸭",
    "卤香 · 干香耐嚼",
    f"""
  {frame(caption="酱板鸭")}
  {plate(cy=320, rx=262)}
  <g filter="url(#soft)">
    <g transform="rotate(-10 330 300)">
      <path d="M238 288 Q286 228 364 238 Q430 248 446 304 Q436 352 370 358 Q286 362 238 310 Z" fill="#7a3428"/>
      <path d="M252 294 Q300 250 366 258 Q414 266 430 304 Q412 334 362 340 Q292 342 252 310 Z" fill="#9a4732" opacity="0.86"/>
      <path d="M296 268 Q322 332 392 334" fill="none" stroke="#5e281f" stroke-width="4"/>
      <path d="M260 308 q34 -12 66 0" fill="none" stroke="#f0c47a" stroke-width="4" opacity="0.75"/>
    </g>
    <g transform="rotate(8 472 342)">
      <path d="M398 356 Q440 304 510 310 Q552 318 558 352 Q542 392 480 396 Q422 396 398 372 Z" fill="#8e3f2d"/>
      <path d="M414 356 Q450 324 506 330 Q536 336 542 356 Q522 380 478 382 Q430 382 414 364 Z" fill="#a85238"/>
      <path d="M438 354 Q466 366 512 356" fill="none" stroke="#682d22" stroke-width="4"/>
    </g>
    <g stroke="#e9b85f" stroke-width="4" stroke-linecap="round">
      <path d="M328 242 Q402 288 488 280"/><path d="M344 226 Q402 260 480 260"/>
    </g>
    <g fill="#4f8a46">
      <ellipse cx="302" cy="340" rx="20" ry="7" transform="rotate(-30 302 340)"/>
      <ellipse cx="540" cy="314" rx="20" ry="7" transform="rotate(26 540 314)"/>
      <ellipse cx="452" cy="310" rx="18" ry="6" transform="rotate(-8 452 310)"/>
    </g>
    <g fill="#e0a33d"><circle cx="364" cy="294" r="3"/><circle cx="420" cy="322" r="3"/><circle cx="480" cy="342" r="3"/></g>
  </g>
  <text x="400" y="478" text-anchor="middle" font-family="STSong, Songti SC, SimSun, serif" font-size="17" fill="#6b5039" letter-spacing="2">卤得透 · 嚼出湖湘的韧劲</text>
""",
)

# 8 糖油粑粑 ---------------------------------------------------------------
DISHES["dish-cake"] = (
    "糖油粑粑",
    "甜糯 · 街头小吃",
    f"""
  {frame(caption="糖油粑粑")}
  {plate(cy=328, rx=252)}
  {steam((330, 420), 180)}
  <g filter="url(#soft)">
    <ellipse cx="338" cy="344" rx="114" ry="38" fill="#b9772f" opacity="0.55"/>
    <g>
      <ellipse cx="322" cy="320" rx="92" ry="54" fill="#b96f29"/>
      <ellipse cx="322" cy="308" rx="92" ry="50" fill="#dc9141"/>
      <path d="M248 306 Q322 264 396 306" fill="none" stroke="#f5c36b" stroke-width="9" stroke-linecap="round" opacity="0.7"/>
    </g>
    <g>
      <ellipse cx="456" cy="326" rx="88" ry="50" fill="#a96325"/>
      <ellipse cx="456" cy="316" rx="88" ry="46" fill="#e2a14f"/>
      <path d="M386 316 Q456 278 526 316" fill="none" stroke="#f8d183" stroke-width="9" stroke-linecap="round" opacity="0.7"/>
    </g>
    <g>
      <ellipse cx="392" cy="358" rx="104" ry="55" fill="#a55f24"/>
      <ellipse cx="392" cy="346" rx="104" ry="50" fill="#eeb55f"/>
      <path d="M304 346 Q392 300 480 346" fill="none" stroke="#ffe0a1" stroke-width="10" stroke-linecap="round" opacity="0.78"/>
      <ellipse cx="372" cy="346" rx="28" ry="12" fill="#ffe9b8" opacity="0.55"/>
    </g>
    <g fill="#f7e3b3">
      <circle cx="270" cy="296" r="4"/><circle cx="340" cy="286" r="4"/><circle cx="412" cy="300" r="4"/>
      <circle cx="490" cy="300" r="4"/><circle cx="446" cy="336" r="4"/><circle cx="326" cy="352" r="4"/>
    </g>
    <path d="M520 376 q38 16 64 -2" fill="none" stroke="#fff4dd" stroke-width="8" stroke-linecap="round" opacity="0.65"/>
  </g>
  <text x="400" y="478" text-anchor="middle" font-family="STSong, Songti SC, SimSun, serif" font-size="17" fill="#6b5039" letter-spacing="2">糖油一裹 · 甜到心里</text>
""",
)

# 9 酸坛泡菜/酸肉 -----------------------------------------------------------
DISHES["dish-pickle"] = (
    "酸坛泡菜",
    "发酵酸 · 开胃",
    f"""
  {frame(caption="酸坛泡菜")}
  <g filter="url(#shadow)">
    <ellipse cx="414" cy="448" rx="170" ry="26" fill="#8e6a4a" opacity="0.25"/>
    <path d="M268 176 Q256 186 264 214 L282 242 Q232 276 234 362 Q240 436 400 440 Q560 436 566 362 Q568 276 518 242 L536 214 Q544 186 532 176 Z" fill="#e8d9be" opacity="0.9"/>
    <path d="M240 346 Q400 382 560 346 L554 390 Q530 424 400 428 Q270 424 246 390 Z" fill="#c3a578" opacity="0.7"/>
    <ellipse cx="400" cy="242" rx="120" ry="34" fill="#f6ead1"/>
    <ellipse cx="400" cy="242" rx="98" ry="24" fill="#b76a3b"/>
    <path d="M266 232 q58 -34 124 -10 q-6 34 -60 42 q-56 0 -64 -32" fill="#e4d7bb"/>
    <path d="M278 210 Q400 180 522 210 L518 242 Q400 272 282 242 Z" fill="#a63d2f"/>
    <ellipse cx="400" cy="208" rx="122" ry="28" fill="#c14c38"/>
    <ellipse cx="400" cy="198" rx="82" ry="16" fill="#d98a5b"/>
    <g>
      <rect x="290" y="280" width="68" height="54" rx="14" fill="#e2c16c"/>
      <rect x="368" y="264" width="66" height="60" rx="14" fill="#d5b257"/>
      <rect x="444" y="284" width="68" height="52" rx="14" fill="#e6c97a"/>
      <path d="M302 304 q26 -16 48 2 M380 292 q24 -14 42 4 M456 310 q24 -12 44 2" fill="none" stroke="#b88b37" stroke-width="3" opacity="0.7"/>
    </g>
    <g fill="#c84531">
      <ellipse cx="360" cy="328" rx="35" ry="11" transform="rotate(18 360 328)"/>
      <ellipse cx="448" cy="336" rx="30" ry="10" transform="rotate(-12 448 336)"/>
      <ellipse cx="500" cy="310" rx="22" ry="8" transform="rotate(24 500 310)"/>
    </g>
    <g fill="#5f9449">
      <path d="M276 322 q30 -8 54 12 q-30 18 -54 -12"/><path d="M398 348 q30 -8 52 10 q-28 18 -52 -10"/>
    </g>
    <path d="M296 268 q-4 100 2 130" fill="none" stroke="#fff8e7" stroke-width="10" stroke-linecap="round" opacity="0.35"/>
    <path d="M496 262 q14 92 8 138" fill="none" stroke="#fff8e7" stroke-width="4" stroke-linecap="round" opacity="0.3"/>
  </g>
  <text x="400" y="478" text-anchor="middle" font-family="STSong, Songti SC, SimSun, serif" font-size="17" fill="#6b5039" letter-spacing="2">坛子一开 · 酸香扑鼻</text>
""",
)

# 10 冰糖橙/柑橘 ------------------------------------------------------------
DISHES["dish-orange"] = (
    "冰糖橙",
    "清甜 · 山林果香",
    f"""
  {frame(caption="湖南冰糖橙")}
  <g filter="url(#shadow)">
    <path d="M196 322 Q186 414 260 436 L540 436 Q614 414 604 322 Z" fill="#b07a45"/>
    <path d="M212 342 Q400 382 588 342" fill="none" stroke="#8e5e32" stroke-width="7" opacity="0.8"/>
    <path d="M238 376 Q400 410 562 376" fill="none" stroke="#8e5e32" stroke-width="5" opacity="0.65"/>
    <g>
      <circle cx="300" cy="304" r="72" fill="#e9922b"/>
      <circle cx="296" cy="294" r="68" fill="#f2a43b"/>
      <ellipse cx="272" cy="268" rx="24" ry="14" fill="#ffd184" opacity="0.62" transform="rotate(-25 272 268)"/>
      <path d="M300 232 q4 -32 20 -42" fill="none" stroke="#5d823f" stroke-width="7" stroke-linecap="round"/>
      <path d="M316 214 q34 -22 56 0 q-28 22 -56 0" fill="#6d954d"/>
    </g>
    <g>
      <circle cx="448" cy="280" r="62" fill="#da8626"/>
      <circle cx="445" cy="272" r="58" fill="#f0a13a"/>
      <ellipse cx="425" cy="250" rx="20" ry="11" fill="#ffd48e" opacity="0.6" transform="rotate(-25 425 250)"/>
      <path d="M448 210 q0 -24 16 -32" fill="none" stroke="#5d823f" stroke-width="6" stroke-linecap="round"/>
      <path d="M460 194 q28 -18 46 0 q-23 18 -46 0" fill="#6d954d"/>
    </g>
    <g>
      <circle cx="392" cy="352" r="78" fill="#e28c28"/>
      <circle cx="388" cy="342" r="74" fill="#f7ad43"/>
      <ellipse cx="360" cy="316" rx="30" ry="18" fill="#ffe0a1" opacity="0.65" transform="rotate(-24 360 316)"/>
      <path d="M390 272 q0 -32 22 -42" fill="none" stroke="#5d823f" stroke-width="8" stroke-linecap="round"/>
      <path d="M408 246 q40 -24 64 2 q-32 24 -64 -2" fill="#6d954d"/>
      <circle cx="470" cy="348" r="48" fill="#db8728"/>
      <circle cx="468" cy="342" r="45" fill="#f4a63c"/>
      <ellipse cx="452" cy="324" rx="18" ry="10" fill="#ffdc99" opacity="0.6" transform="rotate(-20 452 324)"/>
    </g>
    <g>
      <circle cx="250" cy="366" r="42" fill="#da8626"/>
      <circle cx="248" cy="360" r="39" fill="#f2a23a"/>
      <ellipse cx="235" cy="345" rx="15" ry="9" fill="#ffda94" opacity="0.55" transform="rotate(-25 235 345)"/>
    </g>
    <g fill="#f2a43b"><circle cx="206" cy="318" r="24"/><circle cx="582" cy="320" r="26"/></g>
  </g>
  <text x="400" y="478" text-anchor="middle" font-family="STSong, Songti SC, SimSun, serif" font-size="17" fill="#6b5039" letter-spacing="2">雪峰山下的清甜 · 冰糖橙</text>
""",
)

# 11 腌腊制品 ---------------------------------------------------------------
DISHES["dish-cured"] = (
    "腌腊制品",
    "烟熏 · 年味",
    f"""
  {frame(caption="湘西腌腊")}
  <g filter="url(#shadow)">
    <rect x="112" y="126" width="576" height="18" rx="9" fill="#6b452d"/>
    <rect x="142" y="138" width="16" height="230" rx="8" fill="#7a5035"/>
    <rect x="642" y="138" width="16" height="230" rx="8" fill="#7a5035"/>
    <g stroke="#c9a575" stroke-width="4">
      <path d="M244 146 L244 214"/><path d="M334 146 L334 196"/><path d="M432 146 L432 220"/><path d="M524 146 L524 200"/><path d="M590 146 L590 228"/>
    </g>
    <g filter="url(#soft)">
      <path d="M212 214 Q244 196 276 214 L276 342 Q244 366 212 342 Z" fill="#8e3f2c"/>
      <path d="M222 232 Q244 220 266 232 L266 336 Q244 352 222 336 Z" fill="#b45d3e"/>
      <path d="M220 264 Q244 250 268 264 M220 298 Q244 284 268 298" fill="none" stroke="#e3b880" stroke-width="8" opacity="0.72"/>
      <path d="M302 196 Q334 180 366 198 L366 312 Q334 334 302 312 Z" fill="#71301f"/>
      <path d="M314 212 Q334 202 354 214 L354 306 Q334 320 314 306 Z" fill="#9d4930"/>
      <ellipse cx="334" cy="252" rx="13" ry="9" fill="#e8bd80" opacity="0.7"/><ellipse cx="334" cy="286" rx="13" ry="9" fill="#e8bd80" opacity="0.7"/>
      <path d="M400 220 Q432 202 464 220 L464 364 Q432 390 400 364 Z" fill="#7d3424"/>
      <path d="M412 246 Q432 234 452 246 L452 352 Q432 368 412 352 Z" fill="#a24b31"/>
      <path d="M408 272 Q432 262 456 274 M408 310 Q432 298 456 312" fill="none" stroke="#e2b577" stroke-width="9" opacity="0.65"/>
      <path d="M494 200 Q524 184 554 202 L554 324 Q524 350 494 324 Z" fill="#8b3a25"/>
      <path d="M504 214 Q524 204 544 216 L544 320 Q524 338 504 320 Z" fill="#b9643e"/>
      <g fill="#e8bd80" opacity="0.65"><circle cx="524" cy="246" r="6"/><circle cx="524" cy="280" r="6"/><circle cx="524" cy="310" r="6"/></g>
      <path d="M562 228 Q590 212 618 228 L618 342 Q590 364 562 342 Z" fill="#71301f"/>
      <path d="M572 242 Q590 232 608 244 L608 334 Q590 350 572 334 Z" fill="#9f4a30"/>
      <g fill="#e8bd80" opacity="0.7"><circle cx="590" cy="268" r="5"/><circle cx="590" cy="302" r="5"/></g>
    </g>
    <g fill="none" stroke="#fff5e2" stroke-width="7" stroke-linecap="round" opacity="0.28">
      <path d="M218 160 C198 190 246 208 216 236"/><path d="M338 160 C316 186 364 204 336 232"/><path d="M430 160 C408 188 456 206 426 238"/><path d="M526 160 C504 184 552 202 522 236"/>
    </g>
  </g>
  <text x="400" y="478" text-anchor="middle" font-family="STSong, Songti SC, SimSun, serif" font-size="17" fill="#6b5039" letter-spacing="2">柴火烟熏 · 把年味挂起来</text>
""",
)

# 12 时令蔬菜/斋菜 ----------------------------------------------------------
DISHES["dish-veggie"] = (
    "时令蔬菜",
    "清鲜 · 山野本味",
    f"""
  {frame(caption="时令山野菜")}
  {plate(cy=316, rx=250)}
  {steam((340, 460), 150)}
  <g filter="url(#soft)">
    <g fill="#5b8f47">
      <path d="M252 310 Q260 226 336 250 Q382 266 356 336 Q308 386 252 310 Z"/>
      <path d="M316 286 Q328 204 414 220 Q474 238 444 312 Q376 356 316 286 Z"/>
    </g>
    <g fill="#76a85a">
      <path d="M256 306 Q290 248 342 270 Q356 312 318 336 Q278 350 256 306 Z"/>
      <path d="M328 276 Q360 220 420 240 Q444 284 410 312 Q360 334 328 276 Z"/>
    </g>
    <g fill="none" stroke="#d7e8bf" stroke-width="4" opacity="0.8">
      <path d="M280 306 Q312 286 352 306"/><path d="M360 278 Q392 258 430 274"/>
    </g>
    <g fill="#f3e3c2">
      <path d="M458 300 Q484 264 514 296 Q514 340 484 350 Q452 338 458 300 Z"/>
      <path d="M398 322 Q424 286 454 322 Q454 362 424 370 Q394 356 398 322 Z"/>
    </g>
    <g fill="#bf8a4f">
      <path d="M462 308 Q480 286 502 306 Q502 332 482 344 Q456 330 462 308 Z" opacity="0.65"/>
      <path d="M402 330 Q422 304 444 328 Q446 350 424 360 Q402 348 402 330 Z" opacity="0.6"/>
    </g>
    <g fill="#e6a93e">
      <ellipse cx="278" cy="330" rx="18" ry="9" transform="rotate(26 278 330)"/>
      <ellipse cx="380" cy="344" rx="18" ry="8" transform="rotate(-14 380 344)"/>
      <ellipse cx="444" cy="290" rx="16" ry="8" transform="rotate(30 444 290)"/>
    </g>
    <g fill="#c74a33">
      <ellipse cx="330" cy="342" rx="16" ry="7" transform="rotate(22 330 342)"/>
      <ellipse cx="500" cy="328" rx="14" ry="6" transform="rotate(-20 500 328)"/>
    </g>
    <g fill="#fff5df">
      <circle cx="300" cy="310" r="4"/><circle cx="396" cy="294" r="4"/><circle cx="478" cy="314" r="3.5"/><circle cx="424" cy="340" r="3.5"/>
    </g>
  </g>
  <text x="400" y="478" text-anchor="middle" font-family="STSong, Songti SC, SimSun, serif" font-size="17" fill="#6b5039" letter-spacing="2">山野清鲜 · 一碗春天</text>
""",
)

# 13 香芋/蒸菜 --------------------------------------------------------------
DISHES["dish-taro"] = (
    "香芋蒸菜",
    "粉糯 · 家常",
    f"""
  {frame(caption="香芋蒸菜")}
  {steam((340, 430), 140)}
  <g filter="url(#shadow)">
    <rect x="196" y="324" width="408" height="86" rx="20" fill="#7c5a3e"/>
    <rect x="210" y="336" width="380" height="18" rx="9" fill="#a77c55"/>
    <ellipse cx="400" cy="324" rx="188" ry="42" fill="#dbbd99"/>
  </g>
  <g filter="url(#soft)">
    <g>
      <path d="M218 322 Q244 262 300 270 Q324 304 310 346 Q268 370 218 322 Z" fill="#9a7892"/>
      <path d="M228 318 Q250 280 292 284 Q306 308 296 332 Q266 348 228 318 Z" fill="#d8c2d1"/>
      <path d="M246 292 Q266 308 294 302 M238 312 Q262 326 300 320" fill="none" stroke="#8b6b83" stroke-width="3" opacity="0.65"/>
    </g>
    <g>
      <path d="M320 302 Q346 238 408 246 Q438 282 426 330 Q376 354 320 302 Z" fill="#a17d98"/>
      <path d="M330 298 Q354 256 400 262 Q420 286 410 314 Q368 334 330 298 Z" fill="#e1cede"/>
      <path d="M350 270 Q366 290 398 288 M340 294 Q368 310 406 304" fill="none" stroke="#8b6b83" stroke-width="3" opacity="0.6"/>
    </g>
    <g>
      <path d="M440 316 Q462 254 524 264 Q552 298 538 342 Q494 364 440 316 Z" fill="#99738d"/>
      <path d="M450 312 Q472 274 514 278 Q532 300 520 328 Q484 344 450 312 Z" fill="#dcc6d6"/>
      <path d="M466 288 Q488 304 524 298 M458 308 Q486 322 520 314" fill="none" stroke="#87647d" stroke-width="3" opacity="0.65"/>
    </g>
    <g fill="#c84c34">
      <ellipse cx="298" cy="344" rx="24" ry="8" transform="rotate(10 298 344)"/>
      <ellipse cx="506" cy="346" rx="22" ry="8" transform="rotate(-14 506 346)"/>
      <ellipse cx="400" cy="350" rx="22" ry="7"/>
    </g>
    <g fill="#5f8f47">
      <path d="M372 242 q18 -18 38 -2 q-18 16 -38 2"/><path d="M548 270 q18 -16 34 0 q-16 14 -34 0"/><path d="M202 270 q16 -16 34 -2 q-16 14 -34 2"/>
    </g>
    <g fill="#e6c37e" opacity="0.85">
      <circle cx="330" cy="256" r="3"/><circle cx="450" cy="274" r="3"/><circle cx="410" cy="336" r="3"/><circle cx="300" cy="328" r="3"/>
    </g>
  </g>
  <text x="400" y="478" text-anchor="middle" font-family="STSong, Songti SC, SimSun, serif" font-size="17" fill="#6b5039" letter-spacing="2">粉糯香芋 · 蒸笼里的家常</text>
""",
)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, (title, sub, body) in DISHES.items():
        svg = wrap("", body)
        (OUT_DIR / f"{name}.svg").write_text(svg, encoding="utf-8")
        print(f"wrote {name}.svg ({len(svg.encode('utf-8'))} bytes) · {title} · {sub}")


if __name__ == "__main__":
    main()
