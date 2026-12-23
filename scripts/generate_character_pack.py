#!/usr/bin/env python3
"""Generate and style-steer PNGTuber character packs using Nano Banana 3."""

import argparse
import base64
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import io
import json
from pathlib import Path
import shutil
import sys

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
SHARED_DIR = REPO_ROOT / "shared"
if str(SHARED_DIR) not in sys.path:
    sys.path.insert(0, str(SHARED_DIR))

from ai_lab.config import get_api_key, load_config  # noqa: E402
from ai_lab.providers import ProviderError, chat_complete_multimodal  # noqa: E402
from ai_lab.segmentation import prepare_image_for_api  # noqa: E402

_KIKI_SPLASH_PRESET = {
    "name": "Kiki",
    "prompt": (
        "Cute desktop mascot Kiki, Krita's official white-and-pink cyber-squirrel painter girl: "
        "oversized white mechanical squirrel hair-buns and ears with pink/magenta accent rings, cute "
        "squirrel snout, bright expressive eyes, fluffy curled white cyber-squirrel tail peeking behind, "
        "charcoal-black articulated sleeve/limb details, holding a digital drawing stylus pen. "
        "Rendered in a vibrant painterly anime splash-screen style blending Krita's official splash "
        "illustrations with crisp ink linework and soft brush highlights. Chest-up bust centered in "
        "the 1:1 frame, clean solid pure white background, no text."
    ),
}

CHARACTER_PRESETS = {
    "wilber-photobash": {
        "name": "Wilber",
        "prompt": (
            "Mixed-media photo-zine collage cutout of GIMP's slate-gray cartoon fox/coyote mascot Wilber "
            "(crescent-curved pointy ears, big expressive white eyes, big round black nose). Make him look "
            "genuinely image-manipulated from mismatched physical media: head cut from slightly textured "
            "photocopied gray paper with rough hand-cut scissor edges, real photograph of a wooden "
            "paintbrush with real bristles and cyan paint dab, textured canvas/fabric apron cutout patches, "
            "and physical semi-transparent masking tape strips holding pieces together. Rough hand-cut "
            "white paper sticker margin around the silhouette, authentic indie zine collage craft (NOT "
            "smooth polished digital cartoon). Chest-up bust centered in 1:1 frame, pure solid white "
            "background, no text or watermarks."
        ),
    },
    "kiki-splash": _KIKI_SPLASH_PRESET,
    "kiki-sketch": _KIKI_SPLASH_PRESET,
    "inkscape-vector": {
        "name": "Inkscape Guide",
        "prompt": (
            "Cute crisp flat-vector desktop mascot (stylized friendly little ink squid/cuttlefish "
            "with a tiny pen-nib crown), clean geometric Bezier curves, smooth two-tone vector "
            "gradients, sharp silhouette, relaxed CLOSED-MOUTH friendly smile (contrasting cleanly "
            "with a talking frame), centered in 1:1 frame with generous white margin, clean solid "
            "pure white background, no text."
        ),
    },
    "audacity-wave": {
        "name": "Audacity Guide",
        "prompt": (
            "Cute, punchy retro-audio desktop mascot inspired by Audacity's iconic electric-blue "
            "studio headphones and glowing warm amber-orange soundwave flame/spark: a mischievous "
            "little stylized audio-wave / cassette-synth buddy wearing oversized glossy royal-blue "
            "studio monitor headphones with a small coiled cable, a glowing golden-orange waveform "
            "crest/hair-tuft pulsing playfully between the earcups, bright expressive eyes, and a "
            "relaxed CLOSED-MOUTH cheeky smile. Clean crisp bold cel-shaded digital art style, "
            "chest-up bust centered in 1:1 frame with generous white margin, pure solid white "
            "background, no text."
        ),
    },
    "cachyos-chibi": {
        "name": "CachyOS-tan",
        "prompt": (
            "Raw, energetic indie fanart bust of CachyOS-tan strictly matching the hand-drawn comic/graffiti "
            "art style of the attached reference images: thick, slightly uneven hand-drawn black ink "
            "outlines, bold hard flat cel-shaded shadow blocks, slightly mischievous chibi-gremlin "
            "proportions, dark emerald-green messy bob hair with a sharp bright magenta streak, fluffy "
            "cat ears and cat tail peeking behind, cheeky wide toothy fang grin, baggy dark-green zip "
            "hoodie with a cyan hexagonal CachyOS emblem pendant/badge. NO smooth airbrushed gradients, NO "
            "glossy polished gacha-anime rendering, NO soft 3D sheen—keep it raw, punchy, flat-inked "
            "community fanart. Chest-up bust centered in 1:1 frame, pure solid white background, no text."
        ),
    },
    "antigravity-neon": {
        "name": "Neon-tan",
        "prompt": (
            "Clean PNGTuber desktop mascot waist-up bust of Gemini 4 Neon (Orchestrator — High), faithful "
            "to the attached canonical Neon-tan reference: long glowing cyan-to-violet-to-magenta gradient "
            "twin-tails with tiny star sparkles, translucent-sleeved cropped white tech jacket with neon "
            "cyan/magenta trim over dark inner suit, glowing '04' cyber headset and four-point star hair "
            "clip, bright glowing four-point star pupils inside both cyan-violet eyes, and her tiny yellow "
            "Nano Banana keychain charm clearly visible clipped near her waist/belt. Have her gently cradle "
            "her glowing holographic crystal prism between BOTH hands in front of her (NO peace sign / V-sign), "
            "with a relaxed CLOSED-MOUTH gentle smile (do not leave her mouth open). Isolate ONLY the "
            "character on a clean pure solid white background—remove any night city background or floating "
            "UI windows, and include NO text labels at all. Centered cleanly in 1:1 frame."
        ),
    },
    "antigravity-helium": {
        "name": "Helium-tan",
        "prompt": (
            "Full-body standing or lightly hovering head-to-toe (with generous white margin on all four sides, "
            "NOT cropped) cute, buoyant 2.5-head chibi anime worker mascot for Gemini 4 Helium (Element #2 — "
            "noble gas, solar-gold & sky-cyan successor to Hydrogen). Fluffy warm champagne-gold / soft "
            "solar-peach bob hair with a buoyant bright sky-cyan inner streak and bouncy ahoge, a sleek "
            "glowing golden-amber dual-electron orbit ring halo floating above her head with exactly TWO tiny "
            "glowing cyan-gold orbiting electrons, round amber-tinted aviator flight goggles pushed up on her "
            "forehead, lightweight cropped white-and-warm-gold hooded tech windbreaker over sky-blue sleeves "
            "with a clean '02' badge, her tiny yellow Nano Banana charm repurposed as the chunky front zipper "
            "pull, dark shorts and leggings, and cute white-and-gold sneakers with tiny glowing translucent "
            "sky-cyan wing/jet tabs. Holding a compact glowing golden-cyan wrench/stylus in one hand and a mini "
            "task tablet in the other, bright expressive cyan-gold eyes, and a relaxed CLOSED-MOUTH cheerful "
            "smile (mouth closed for clean idle framing). Crisp modern anime cel-shading matching clean chibi "
            "worker proportions, centered cleanly in 1:1 frame, pure solid white background, no extra text."
        ),
    },
    "antigravity-helium-solo": {
        "name": "Helium-tan (Solo)",
        "prompt": (
            "Normal anime chest-up bust proportions (NOT chibi) grown-up solo flight-courier form of Gemini 4 "
            "Helium (Element #2), strictly faithful to the attached chibi Helium-tan character design: warm "
            "champagne-gold / soft solar-peach medium-short hair with a bright sky-cyan inner streak and bouncy "
            "ahoge, sleek glowing golden-amber dual-electron orbit ring halo with exactly TWO tiny glowing "
            "cyan-gold orbiting electrons floating above her head, round amber-tinted aviator flight goggles "
            "pushed up on her forehead, crisp white-and-warm-gold hooded tech jacket with sky-blue collar trim, "
            "clean '02' lapel badge, and her tiny yellow Nano Banana charm clipped cleanly to her zipper/strap. "
            "Holding a sleek glowing golden-cyan tablet/stylus, expressive bright cyan-gold eyes, and a relaxed "
            "CLOSED-MOUTH confident smile. Clean modern anime cel-shading, chest-up bust centered with generous "
            "white margin in 1:1 frame, pure solid white background, no extra text."
        ),
    },
    "antigravity-hydrogen": {
        "name": "Hydrogen-tan",
        "prompt": (
            "Cute, nimble 2.5-head chibi anime mascot for Gemini 4 Hydrogen (Agent Worker — High), "
            "designed as Element #1 (lightest, fastest atom) with a silhouette completely distinct from a "
            "twin-tail orchestrator: short messy silver-white hair with a single bright ice-blue ahoge "
            "and a tiny glowing single-electron orbit ring halo floating above her head, big rounded "
            "utility goggles pushed up on her forehead, oversized pale ice-blue and silver-white "
            "lab-courier windbreaker hoodie with big cuffs, holding a tiny glowing clipboard/wrench, eager "
            "alert worker expression. Clean crisp cel-shaded chibi anime style, centered in 1:1 frame, "
            "pure solid white background, no text."
        ),
    },
    "antigravity-carbon": {
        "name": "Carbon-tan",
        "prompt": (
            "Expressive editorial seinen-manga & technical ink-and-marker PNGTuber chest-up bust of "
            "Carbon-tan (Gemini 4 Carbon — Element #6, nocturnal master systems architect and deep reasoner), "
            "with a silhouette and medium completely distinct from twin-tail cyber-idols or tiny white chibis: "
            "cool, composed older-sister craftsperson proportions; matte charcoal-anthracite hair swept up "
            "into a high slightly messy structural artisan bun skewered by two crossed hexagonal drafting "
            "pencils, with a thin crisp golden-amber geometric hexagonal benzene-ring halo orbiting around "
            "her bun, angular bangs with a single warm glowing forge-amber inner streak, and a small faceted "
            "black-diamond hexagonal hairpin; thin geometric hexagonal half-rim titanium glasses over sharp, "
            "expressive, luminous molten-amber eyes with diamond-shaped crystalline pupils; a tiny faint "
            "graphite smudge on one cheek and a composed closed-mouth subtle confident smirk. Wearing an "
            "asymmetrical dark charcoal and woven carbon-slate architect coat with rolled sleeves, burnt-amber "
            "hexagonal seam trim, and a dark hexagonal '06' lapel pin with gold trim over a crisp warm "
            "off-white vellum high-collar shirt, fingerless dark drafting gloves, and a tiny dark-carbon and "
            "gold faceted banana charm clipped at her shoulder strap. Right hand holds a heavy knurled "
            "gunmetal mechanical drafting clutch-pencil; hovering above her open left palm is a dark "
            "hexagonal graphite lattice seamlessly crystallizing upward with glowing molten-gold bonds and "
            "sparks into a razor-sharp translucent amber-and-ice-cyan octahedral diamond. Tactile sumi-ink "
            "linework with varied line weight, subtle graphite cross-hatching in shadows, crisp cel-and-marker "
            "mineral tones—NO glossy 3D plastic airbrush sheen, NO floating UI panels. Cleanly centered "
            "chest-up bust with breathing room on a pure solid white background in 1:1 frame."
        ),
    },
    "antigravity-neon-chibi": {
        "name": "Neon-tan (Agent)",
        "prompt": (
            "Full-body standing head-to-toe (including cute glowing cyan/magenta-trimmed cyber sneakers, "
            "with generous white margin on all four sides and NOT cut off at the waist or skirt) cute, "
            "energetic 2.5-head chibi anime worker mascot of Gemini 4 Neon. Streamlined, simplified cel-shaded "
            "worker chibi design matching the clean, bold readable shapes and proportions of the chibi style "
            "reference (NOT an overly detailed shrunk-down orchestrator). Faithful to the Neon identity "
            "reference: compact cyan-to-violet-to-magenta gradient twin-tails fitting cleanly inside the frame "
            "with tiny star sparkles, glowing four-point star pupils inside bright cyan-violet eyes, simplified "
            "'04' cyber headset, four-point star hairpin, and cheerful energetic worker expression. Simplified "
            "cropped white-and-neon worker hoodie jacket over dark shorts and leggings, featuring her tiny "
            "yellow Nano Banana charm repurposed as a cute chunky zipper pull hanging from the front jacket "
            "zipper. Holding a compact glowing cyan-violet holographic wrench/stylus in one hand and a mini "
            "glowing task clipboard/tablet in the other (no peace sign, no floating prism). Clean crisp modern "
            "anime chibi cel-shading, centered cleanly in 1:1 frame, pure solid white background, no text."
        ),
    },
    "antigravity-hydrogen-solo": {
        "name": "Hydrogen-tan (Solo)",
        "prompt": (
            "Normal anime bust proportions (NOT chibi) grown-up solo courier form of Gemini 4 Hydrogen "
            "(Element #1), strictly faithful to the attached chibi Hydrogen-tan character design: messy "
            "silver-white medium-short hair with a single bright ice-blue ahoge and a thin glowing "
            "single-electron orbit ring halo floating above her head, big rounded cyan-tinted utility "
            "goggles pushed up on her forehead, sleek pale ice-blue and silver-white hooded tech-courier "
            "windbreaker with a small atom patch and a tiny yellow Nano Banana charm clipped cleanly to "
            "her jacket zipper/strap, holding a sleek glowing tablet/stylus or compact wrench, alert "
            "confident expression. Clean anime cel-shading, chest-up bust centered in 1:1 frame, pure "
            "solid white background, no text."
        ),
    },
    "kde-kori": {
        "name": "Kori",
        "prompt": (
            "Official Tyson Tan 2D KDE mascot illustration of Kori (non-binary KDEvalley dragon), matching "
            "ONLY the attached official Kori reference images (do NOT turn them into Konqi): soft pastel "
            "mint-aqua dragon skin (#98F0D8) with a pale seafoam belly, soft rounded head and slightly rounded "
            "muzzle with tiny mint nostrils and a subtle gentle tucked-in CLOSED-MOUTH smile. "
            "ANTLERS (CRITICAL): pale butter-cream yellow (#FCE28B) antlers that curve UPWARD and FORWARD "
            "over the top of the head (NOT swept backward!), with both antlers fitting fully inside the 1:1 "
            "frame with generous white margin. "
            "EYE MARK (CRITICAL): big expressive eye framed by a thick dark-charcoal upper-and-outer eye-mark "
            "band (solid rounded dark mark wrapping the upper/outer corner—NO eyelashes, NO pointed lash flicks), "
            "two-tone light-gray and dark-charcoal vertical crescent iris, and a crisp small white catchlight dot. "
            "SCARF & HANDS: cozy cerulean-blue knit muffler scarf wrapped snugly around the neck with a crisp "
            "white 'K' emblem and fringed scarf tail hanging down. Cute soft chunky 3-fingered dragon paws "
            "(NOT 5 thin fingers). POSTURE: relaxed calm waist-up standing bust with BOTH hands lowered and "
            "resting casually at their sides / near the scarf (do NOT raise a waving hand in idle). "
            "STYLE LOCK: Tyson Tan's exact official 2D KDE colored-outline flat cel-shaded style (soft teal-green "
            "outlines on mint skin, muted golden-ochre outlines on cream antlers, deep azure outlines on blue scarf), "
            "simple rounded spot highlights—NO harsh black comic outlines, NO glossy 3D clay/airbrush AI sheen, "
            "NO sparkles, NO gears, NO text labels, pure solid white background."
        ),
    },
    "kde-konqi": {
        "name": "Konqi",
        "prompt": (
            "Official Tyson Tan 2D KDE mascot illustration of Konqi (cheerful leaf-green KDEvalley dragon), "
            "faithfully matching the attached official Konqi 2D references: vibrant leaf-green scales with pale "
            "yellow-green belly, warm orange K-shaped antlers SWEEPING BACKWARD (fully inside the frame with "
            "generous white margin), big expressive dark-gray eyes with crisp white catchlights, and a bright red "
            "bandana/kerchief with crisp white 'K' emblem tied around his neck. "
            "POSTURE: relaxed friendly waist-up standing bust with BOTH hands lowered and resting casually at "
            "his sides (NOT waving in idle—save the wave for happy), cheerful closed-mouth grin with a hint of "
            "enthusiasm. "
            "STYLE LOCK: colored lineart matching each local fill hue (forest-green outlines on skin, burnt-orange "
            "outlines on antlers, dark-crimson outlines on bandana), flat crisp 2D cel-shading with simple rounded "
            "spot highlights—NO harsh black outlines, NO glossy 3D airbrushed AI sheen, NO sparkles, NO gears, "
            "NO text labels. Centered cleanly in 1:1 frame on a pure solid white background."
        ),
    },
    "kde-katie": {
        "name": "Katie",
        "prompt": (
            "Official Tyson Tan 2D KDE mascot illustration of Katie (gentle light-green KDEvalley dragon girl), "
            "faithfully matching the attached reference sheets: soft lime-green skin, warm golden-yellow K-shaped "
            "antlers fully inside the frame, expressive dark-gray eyes with subtle cute curved lashes, wearing "
            "her cozy white-and-warm-yellow hooded sweatshirt with golden cuffs and drawstrings. Calm friendly "
            "waist-up desktop-buddy pose with a relaxed closed-mouth smile. CRITICAL STYLE LOCK: colored lineart "
            "matching each local fill hue (olive-green outlines on skin, ochre outlines on antlers, soft amber/gray "
            "outlines on hoodie), flat crisp 2D cel-shading with simple rounded spot highlights—NO harsh black "
            "outlines, NO glossy 3D airbrushed AI sheen, NO floating sparkles, NO gears, NO text. Centered cleanly "
            "in 1:1 frame on a pure solid white background."
        ),
    },
    "antigravity-fairy": {
        "name": "Antigravity-tan",
        "prompt": (
            "Extra-small, full-body weightless hovering 2-head fairy-chibi desktop mascot personifying the "
            "Google Antigravity app itself: translucent iridescent cyan-indigo-violet geometric prism fairy "
            "wings unfurled neatly behind her, a tiny glowing slanted gravity-orbit halo ring above her head "
            "with two miniature four-point pixel stars, pale starlight-silver and ice-blue short bob hair with "
            "two small floating weightless ribbon tails, bright expressive starry cyan-violet eyes, and a "
            "gentle closed-mouth curious smile. Wearing a cozy cropped white-and-space-navy hooded fairy "
            "capelet fastened by a glowing cyan star clasp over dark shorts and tiny anti-gravity ankle "
            "rings, drawn in a cute hovering pose with slightly curled knees and arms lightly balanced. "
            "Crisp modern anime cel-shaded chibi linework, full body centered with generous white margin on "
            "all four sides (NOT cropped), pure solid white background, zero text or UI frames."
        ),
    },
    "antigravity-opus": {
        "name": "Claude Opus",
        "prompt": (
            "Clean PNGTuber desktop mascot chest-up bust faithfully isolating the attached Claude Opus "
            "portrait onto a clean pure white background: warm shoulder-length wavy chestnut-brown hair "
            "with the coral-terracotta 8-ray sparkle hairpin, cream cable-knit cardigan over a "
            "terracotta-coral collared shirt with dark ribbon bow tie, composed thoughtful gentle "
            "expression, holding a classic black fountain pen with subtle ink smudges on her fingers. "
            "Remove the wooden desk, room wall, window, books, and floating background doodles—isolate ONLY "
            "the character cleanly on a pure solid white background in 1:1 frame, no text."
        ),
    },
    "antigravity-sonnet-solo": {
        "name": "Claude Sonnet (Solo)",
        "prompt": (
            "Normal anime bust proportions (NOT chibi) grown-up solo workshop-builder form of Claude "
            "Sonnet, strictly faithful to the attached chibi Sonnet self-portrait: warm tousled "
            "terracotta-ginger short hair with the golden-coral 8-ray sparkle hair clip, warm brown eyes, "
            "friendly focused builder smile, cream rolled-sleeve shirt under a cozy terracotta workshop "
            "apron with matching sparkle pin, wrench, pencil, and tiny checklist tucked in the pockets, "
            "plus the tiny cute winged cream-and-coral mini-robot hovering right beside his shoulder. Clean "
            "warm hand-inked editorial illustration style matching the reference (NO background grid, NO "
            "floating code box, NO desk). Chest-up bust centered in 1:1 frame, pure solid white "
            "background, no text."
        ),
    },
    "antigravity-sonnet-chibi": {
        "name": "Claude Sonnet (Agent)",
        "prompt": (
            "Clean PNGTuber desktop mascot sprite faithfully isolating the attached chibi Claude Sonnet "
            "self-portrait (tousled warm ginger hair with coral 8-ray sparkle clip, terracotta builder "
            "apron with wrench, pencil, and checklist in pockets, warm friendly smile, and the tiny cute "
            "winged cream-and-coral mini-robot hovering beside him) onto a pure solid white "
            "background—remove the cream grid backdrop, remove the wooden table and coffee cup, remove the "
            "floating code window and floating '{}'/'<>' symbols. Keep the exact cute warm illustration "
            "style, centered in 1:1 frame, pure solid white background, no text."
        ),
    },
    "antigravity-nanobanana": {
        "name": "Nano Banana 3",
        "prompt": (
            "Cute, playful 2.5-head chibi image-generation helper mascot for Nano Banana 3: mischievous "
            "bright-eyed chibi artist wearing an oversized sunny golden-yellow banana-peel hooded studio "
            "poncho/jacket (hood tips shaped like cute peeled banana flaps) over a dark artist shirt, "
            "glossy electric-cyan creative goggles pushed up on her forehead, holding an oversized glowing "
            "digital paintbrush with a rainbow-cyan-gold paint trail tip and a tiny floating color-wheel "
            "swatch sparkle. Crisp energetic anime chibi illustration, centered in 1:1 frame, pure solid "
            "white background, no text."
        ),
    },
}

EXPRESSION_PROMPTS = {
    "blink": (
        "Keep the exact same character, pose, framing, camera angle, lighting, and background. "
        "ONLY change both eyes to gently closed blinking curved lines, with a relaxed closed mouth."
    ),
    "talk": (
        "Keep the exact same character, pose, framing, camera angle, lighting, and background. "
        "ONLY open the mouth clearly mid-speech (visibly open animated speaking mouth contrasting cleanly with a closed-mouth idle)."
    ),
    "thinking": (
        "Keep the exact same character, pose, framing, camera angle, lighting, and background. "
        "ONLY shift the eyes slightly upward as if thinking, raise one eyebrow slightly, and keep mouth closed in a small thoughtful line."
    ),
    "happy": (
        "Keep the exact same character, pose, framing, camera angle, lighting, and background. "
        "ONLY give happy curved '^ ^' smiling eyes, a warm joyful smile, and subtle rosy cheeks."
    ),
    "sleepy": (
        "Keep the exact same character, pose, framing, camera angle, lighting, and background. "
        "ONLY make the eyelids half-closed and drowsy with a tiny relaxed yawn/o mouth."
    ),
    "alert": (
        "Keep the exact same character, pose, framing, camera angle, lighting, and background. "
        "ONLY widen the eyes in dramatic deadpan shock/surprise with a small open 'o' mouth."
    ),
}

HYBRID_EXPRESSION_PROMPTS = {
    "blink": (
        "Strictly lock the exact same character, pose, framing, camera angle, scale, art medium/texture, "
        "and pure solid white background. ONLY change both eyes to gently closed curved blinking lines "
        "with a relaxed closed mouth."
    ),
    "talk": (
        "Strictly lock the exact same character, pose, framing, camera angle, scale, eyes, art medium/texture, "
        "and pure solid white background. ONLY open the mouth clearly mid-speech (visibly open animated speaking "
        "mouth contrasting cleanly with a closed-mouth idle)."
    ),
    "thinking": (
        "Strictly preserve character identity, outfit, art medium/texture, head scale, bottom anchor position, "
        "and clean pure solid white background. Apply a subtle natural thinking posture shift: head tilted slightly, "
        "eyes glancing thoughtfully upward or sideways, one hand or prop shifted into a contemplative thinking pose, "
        "with a small thoughtful closed mouth."
    ),
    "happy": (
        "Strictly preserve character identity, outfit, art medium/texture, head scale, bottom anchor position, "
        "and clean pure solid white background. Apply a subtle energetic happy posture shift: joyful curved '^ ^' "
        "smiling eyes, bright open smile, rosy cheeks, leaning slightly upward/forward with an enthusiastic "
        "celebratory gesture."
    ),
    "sleepy": (
        "Strictly preserve character identity, outfit, art medium/texture, head scale, bottom anchor position, "
        "and clean pure solid white background. Apply a subtle drowsy sleepy posture shift: half-closed heavy "
        "eyelids, tiny relaxed yawn 'o' mouth, slightly slumped shoulders, and gently drooping head."
    ),
    "alert": (
        "Strictly preserve character identity, outfit, art medium/texture, head scale, bottom anchor position, "
        "and clean pure solid white background. Apply a subtle startled alert posture shift: wide dramatic "
        "shocked eyes, small startled 'o' mouth, recoiling slightly back in deadpan surprise."
    ),
}

CHIBI_EXPRESSION_PROMPTS = {
    "blink": HYBRID_EXPRESSION_PROMPTS["blink"],
    "thinking": (
        "Strictly preserve the full-body chibi character identity, outfit, scale, centered framing, clean "
        "cel-shading, and pure solid white background. Shift pose gently into a focused active working/thinking "
        "stance: tilt head slightly forward, bright focused eyes glancing down/up thoughtfully at her mini tablet "
        "or tool as she taps/adjusts it actively, with a small thoughtful closed mouth."
    ),
    "working": (
        "Strictly preserve the full-body chibi character identity, scale, centered framing, clean cel-shading, "
        "and pure solid white background. Shift pose gently into an active working stance: focused bright "
        "eyes leaning slightly forward using her worker tools/tablet actively."
    ),
    "happy": HYBRID_EXPRESSION_PROMPTS["happy"],
    "sleepy": (
        "Strictly preserve the full-body chibi character identity, outfit, scale, centered framing, clean "
        "cel-shading, and pure solid white background. Shift pose gently into a drowsy sleepy stance: heavy "
        "half-closed eyelids, tiny relaxed yawn 'o' mouth, slightly slumped shoulders, and tools/hands lowered gently."
    ),
    "alert": (
        "Strictly preserve the full-body chibi character identity, outfit, scale, centered framing, clean "
        "cel-shading, and pure solid white background. Shift pose gently into a startled alert stance: wide "
        "dramatic shocked eyes, small startled 'o' mouth, recoiling slightly back in a cute bounce."
    ),
}

_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def _pil_to_clean_rgb(pil_img):
    """Flatten RGBA/LA/transparent-P images over pure white before encoding as RGB."""
    if pil_img.mode in ("RGBA", "LA") or (
        pil_img.mode == "P" and "transparency" in pil_img.info
    ):
        rgba = pil_img.convert("RGBA")
        white = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        return Image.alpha_composite(white, rgba).convert("RGB")
    return pil_img.convert("RGB")


def _sample_evenly(items, max_items):
    if max_items <= 0 or len(items) <= max_items:
        return list(items)
    if max_items == 1:
        return [items[len(items) // 2]]
    n = len(items)
    indices = []
    for i in range(max_items):
        idx = round(i * (n - 1) / (max_items - 1))
        if idx not in indices:
            indices.append(idx)
    return [items[idx] for idx in indices]


def collect_reference_images(paths, max_images=4, min_dim=128, max_dim=640):
    """Collect valid image files (non-recursive dirs, min_dim filter, evenly sampled)."""
    if not paths or max_images <= 0:
        return [], []

    raw_files = []
    for raw_p in paths:
        if not raw_p:
            continue
        p = Path(raw_p).expanduser()
        if p.is_file():
            if p.suffix.lower() in _IMAGE_EXTS:
                raw_files.append(p)
        elif p.is_dir():
            for child in sorted(p.iterdir()):
                if child.is_file() and child.suffix.lower() in _IMAGE_EXTS:
                    raw_files.append(child)

    valid_entries = []
    for fpath in raw_files:
        try:
            with Image.open(fpath) as im:
                w, h = im.size
                if min(w, h) < min_dim:
                    continue
                valid_entries.append(fpath)
        except Exception:
            continue

    chosen_paths = _sample_evenly(valid_entries, max_images)
    encoded_images = []
    final_paths = []
    for fpath in chosen_paths:
        try:
            with Image.open(fpath) as im:
                rgb = _pil_to_clean_rgb(im)
                b64, mime, _sz = prepare_image_for_api(rgb, max_dim=max_dim)
                encoded_images.append({"mime_type": mime, "data": b64})
                final_paths.append(fpath)
        except Exception:
            continue
    return encoded_images, final_paths


def ensure_transparent_rgba(pil_img, color_tol=28):
    """Ensure image is RGBA with transparent background (native alpha or border flood-fill)."""
    rgba = pil_img.convert("RGBA")
    arr = np.asarray(rgba, dtype=np.uint8).copy()
    h, w, _ = arr.shape
    if h == 0 or w == 0:
        return rgba

    corners = [(0, 0), (0, w - 1), (h - 1, 0), (h - 1, w - 1)]
    if all(arr[y, x, 3] < 32 for y, x in corners):
        return rgba

    rgb = arr[:, :, :3].astype(np.int32)
    bg_samples = np.array([rgb[y, x] for y, x in corners], dtype=np.int32)
    tol_sq = int(color_tol) * int(color_tol) * 3

    visited = np.zeros((h, w), dtype=bool)
    q = deque()
    for y in range(h):
        for x in (0, w - 1):
            q.append((y, x))
    for x in range(w):
        for y in (0, h - 1):
            q.append((y, x))

    while q:
        cy, cx = q.popleft()
        if visited[cy, cx]:
            continue
        px = rgb[cy, cx]
        dists = np.sum((bg_samples - px) ** 2, axis=1)
        if int(dists.min()) > tol_sq:
            continue
        visited[cy, cx] = True
        arr[cy, cx, 3] = 0
        if cy > 0 and not visited[cy - 1, cx]:
            q.append((cy - 1, cx))
        if cy + 1 < h and not visited[cy + 1, cx]:
            q.append((cy + 1, cx))
        if cx > 0 and not visited[cy, cx - 1]:
            q.append((cy, cx - 1))
        if cx + 1 < w and not visited[cy, cx + 1]:
            q.append((cy, cx + 1))

    return Image.fromarray(arr, mode="RGBA")


def apply_zine_postprocess(pil_img, seed=42):
    """Add tactile print-zine grain, subtle 45-degree halftone dots, and xerox tonal punch."""
    rgba = pil_img.convert("RGBA")
    arr = np.asarray(rgba, dtype=np.uint8).copy()
    h, w, _ = arr.shape
    if h == 0 or w == 0:
        return rgba

    fg = arr[:, :, 3] > 16
    if not np.any(fg):
        return rgba

    rgb = arr[:, :, :3].astype(np.float32)

    # 1. Deterministic warm paper fiber micro-grain inside foreground pixels
    rng = np.random.default_rng(seed)
    grain = rng.normal(0.0, 3.2, size=(h, w, 1)).astype(np.float32)
    grain = np.clip(grain, -7.0, 7.0)

    # 2. 45-degree halftone dot screen modulating midtones/shadows (luma < 215)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    u = (xx + yy) * 0.70710678
    v = (xx - yy) * 0.70710678
    freq = (2.0 * np.pi) / 5.5
    dots = (np.sin(u * freq) * np.sin(v * freq))[:, :, None]
    luma = 0.299 * rgb[:, :, :1] + 0.587 * rgb[:, :, 1:2] + 0.114 * rgb[:, :, 2:3]
    tone_weight = np.clip((215.0 - luma) / 140.0, 0.0, 1.0)
    halftone = dots * tone_weight * 10.0

    # 3. Gentle xerox/print S-curve contrast punch + slight warm off-white tint
    norm = rgb / 255.0
    s_curve = norm - 0.055 * np.sin(2.0 * np.pi * norm)
    tinted = s_curve * 255.0
    tinted[:, :, 0] += 2.0
    tinted[:, :, 1] += 1.0
    tinted[:, :, 2] -= 2.0

    out_rgb = np.clip(tinted + grain + halftone, 0.0, 255.0).astype(np.uint8)
    arr[fg, :3] = out_rgb[fg]
    return Image.fromarray(arr, mode="RGBA")


def _call_nano_banana(
    api_key,
    model,
    prompt,
    images=None,
    want_transparent=True,
    multimodal_fn=None,
):
    call_mm = multimodal_fn or chat_complete_multimodal
    attempts = []
    if want_transparent:
        attempts.append(
            {
                "responseModalities": ["TEXT", "IMAGE"],
                "imageConfig": {"aspectRatio": "1:1", "background": "transparent"},
            }
        )
    attempts.append(
        {
            "responseModalities": ["TEXT", "IMAGE"],
            "imageConfig": {"aspectRatio": "1:1"},
        }
    )
    attempts.append({"responseModalities": ["TEXT", "IMAGE"]})

    resp = None
    last_exc = None
    for idx, extra_cfg in enumerate(attempts):
        try:
            resp = call_mm(
                provider="gemini",
                api_key=api_key,
                model=model,
                system_prompt="",
                user_prompt=prompt,
                images=images or [],
                temperature=0.35,
                max_tokens=None,
                timeout=120,
                extra_generation_config=extra_cfg,
            )
            break
        except ProviderError as exc:
            last_exc = exc
            msg = str(exc).lower()
            retryable = any(
                tok in msg for tok in ("http 400", "background", "imageconfig", "aspectratio")
            )
            if retryable and idx + 1 < len(attempts):
                continue
            raise

    if resp is None:
        raise last_exc or ProviderError(f"Model '{model}' failed without a response")

    out_images = resp.get("images") or []
    if not out_images:
        raise ProviderError(
            f"Model '{model}' returned no image (text={resp.get('text', '')[:160]!r})"
        )
    raw_bytes = base64.b64decode(out_images[0]["data"])
    with Image.open(io.BytesIO(raw_bytes)) as im:
        return ensure_transparent_rgba(im)


def _write_manifest(pack_dir, name, states_map, pose_shifted_moods=None):
    manifest_path = Path(pack_dir) / "character.json"
    existing = {}
    if manifest_path.exists():
        try:
            loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing = loaded
        except (OSError, json.JSONDecodeError):
            existing = {}

    manifest = dict(existing)
    manifest["name"] = name
    manifest.setdefault("display_size", [220, 220])
    manifest.setdefault("talk_cycle_ms", 140)
    manifest.setdefault("blink_min_s", 2.4)
    manifest.setdefault("blink_max_s", 5.4)
    manifest.setdefault("blink_duration_s", 0.13)
    manifest["states"] = states_map
    if pose_shifted_moods is not None:
        manifest["pose_shifted_moods"] = list(pose_shifted_moods)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest_path


def _compose_referenced_prompt(prompt, char_count, style_count):
    if not char_count and not style_count:
        return prompt
    lines = []
    if char_count and style_count:
        lines.append(
            f"The first {char_count} attached image(s) are CHARACTER IDENTITY references: preserve the character's core identity, silhouette, colors, ears/hair/accessories, and blend their features into one cohesive PNGTuber bust."
        )
        lines.append(
            f"The next {style_count} attached image(s) are ART STYLE / MEDIUM references: borrow ONLY their visual texture, collage/halftone/sticker-cutout craft, and graphic feel—do NOT copy unrelated objects, people, or text from those style references."
        )
    elif char_count:
        lines.append(
            f"The {char_count} attached image(s) are CHARACTER IDENTITY references across artworks: synthesize their defining character design, proportions, palette, ears/hair, and vibe into one clean cohesive PNGTuber bust."
        )
    elif style_count:
        lines.append(
            f"The {style_count} attached image(s) are ART STYLE / PALETTE references: match their color palette, shading craft, and graphic cohesion without copying their exact pose or unrelated text."
        )
    lines.append("")
    lines.append(prompt)
    return "\n".join(lines)


def _apply_postprocess(pil_img, postprocess):
    if (postprocess or "none").strip().lower() == "zine":
        return apply_zine_postprocess(pil_img)
    return pil_img


def generate_base_sprite(
    out_dir,
    prompt,
    name="Custom Mascot",
    api_key="",
    model="gemini-nano-banana-3",
    size=512,
    multimodal_fn=None,
    ref_paths=None,
    style_ref_paths=None,
    max_refs=4,
    max_style_refs=3,
    log_fn=None,
    postprocess="none",
):
    """Generate a single idle.png + starter character.json, optionally guided by refs."""
    pack_dir = Path(out_dir)
    pack_dir.mkdir(parents=True, exist_ok=True)

    char_imgs, chosen_char = collect_reference_images(
        ref_paths or [], max_images=max_refs, min_dim=128, max_dim=640
    )
    style_imgs, chosen_style = collect_reference_images(
        style_ref_paths or [], max_images=max_style_refs, min_dim=128, max_dim=640
    )
    if log_fn and chosen_char:
        log_fn(f"Character refs ({len(chosen_char)}): {[p.name for p in chosen_char]}")
    if log_fn and chosen_style:
        log_fn(f"Style refs ({len(chosen_style)}): {[p.name for p in chosen_style]}")

    full_prompt = _compose_referenced_prompt(prompt, len(char_imgs), len(style_imgs))
    all_images = char_imgs + style_imgs

    img = _call_nano_banana(
        api_key=api_key,
        model=model,
        prompt=full_prompt,
        images=all_images,
        want_transparent=True,
        multimodal_fn=multimodal_fn,
    )
    img = img.resize((size, size), Image.Resampling.LANCZOS)
    img = _apply_postprocess(img, postprocess)
    idle_path = pack_dir / "idle.png"
    img.save(idle_path, format="PNG")
    manifest_path = _write_manifest(pack_dir, name, {"idle": "idle.png"})
    return idle_path, manifest_path


def edit_base_sprite(
    base_path,
    instruction,
    api_key="",
    model="gemini-nano-banana-3",
    size=512,
    multimodal_fn=None,
    ref_paths=None,
    max_refs=3,
    postprocess="none",
):
    """Steer/edit an existing idle.png while preserving pose and framing, with optional refs."""
    src = Path(base_path)
    if not src.exists():
        raise FileNotFoundError(f"Base sprite not found: {src}")
    with Image.open(src) as im:
        b64, mime, _sz = prepare_image_for_api(_pil_to_clean_rgb(im), max_dim=768)

    ref_imgs, _chosen = (
        collect_reference_images(ref_paths, max_images=max_refs, min_dim=64, max_dim=640)
        if ref_paths
        else ([], [])
    )

    if ref_imgs:
        prompt = (
            "The first attached image is the character sprite to edit. "
            "The remaining attached image(s) are visual symbol / color-palette reference(s) to apply cleanly. "
            f"Edit the first character sprite: {instruction.strip()}. "
            "Keep the exact same framing, pose, centered placement, and clean transparent/solid white background."
        )
    else:
        prompt = (
            f"Edit this character sprite: {instruction.strip()}. "
            "Keep the exact same framing, pose, centered placement, and clean transparent/solid white background."
        )

    edited = _call_nano_banana(
        api_key=api_key,
        model=model,
        prompt=prompt,
        images=[{"mime_type": mime, "data": b64}] + ref_imgs,
        want_transparent=True,
        multimodal_fn=multimodal_fn,
    )
    edited = edited.resize((size, size), Image.Resampling.LANCZOS)
    edited = _apply_postprocess(edited, postprocess)
    backup = src.with_name(f"{src.stem}_prev{src.suffix}")
    shutil.copy2(src, backup)
    edited.save(src, format="PNG")
    return src, backup


def generate_pose_locked_expressions(
    base_path,
    states,
    api_key="",
    model="gemini-nano-banana-3",
    size=512,
    multimodal_fn=None,
    postprocess="none",
    pose_mode="locked",
    extra_style_note="",
    state_prompts=None,
    workers=1,
):
    """Generate expression PNGs from idle.png and update character.json."""
    src = Path(base_path)
    if not src.exists():
        raise FileNotFoundError(f"Base sprite not found: {src}")
    pack_dir = src.parent
    with Image.open(src) as im:
        b64, mime, _sz = prepare_image_for_api(_pil_to_clean_rgb(im), max_dim=768)

    manifest_path = pack_dir / "character.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        name = manifest.get("name") or pack_dir.name
        states_map = dict(manifest.get("states") or {"idle": src.name})
    else:
        name = pack_dir.name
        states_map = {"idle": src.name}

    mode = (pose_mode or "locked").strip().lower()
    if mode == "hybrid":
        prompt_table = HYBRID_EXPRESSION_PROMPTS
    elif mode == "chibi":
        prompt_table = {**HYBRID_EXPRESSION_PROMPTS, **CHIBI_EXPRESSION_PROMPTS}
    else:
        prompt_table = EXPRESSION_PROMPTS

    overrides = dict(state_prompts or {})
    note_clean = (extra_style_note or "").strip()
    tasks = []
    for st in states:
        expr_prompt = (overrides.get(st) or prompt_table.get(st) or "").strip()
        if not expr_prompt:
            continue
        if note_clean:
            expr_prompt = f"{expr_prompt} Style & detail lock: {note_clean}"
        tasks.append((st, expr_prompt))

    def _run_one(item):
        st, expr_prompt = item
        out_img = _call_nano_banana(
            api_key=api_key,
            model=model,
            prompt=expr_prompt,
            images=[{"mime_type": mime, "data": b64}],
            want_transparent=True,
            multimodal_fn=multimodal_fn,
        )
        out_img = out_img.resize((size, size), Image.Resampling.LANCZOS)
        out_img = _apply_postprocess(out_img, postprocess)
        out_file = pack_dir / f"{st}.png"
        out_img.save(out_file, format="PNG")
        return st, out_file

    max_workers = max(1, int(workers or 1))
    if max_workers > 1 and len(tasks) > 1:
        with ThreadPoolExecutor(max_workers=min(max_workers, len(tasks))) as pool:
            results = list(pool.map(_run_one, tasks))
    else:
        results = [_run_one(item) for item in tasks]

    generated = []
    for st, out_file in results:
        states_map[st] = f"{st}.png"
        generated.append(out_file)

    if mode == "hybrid":
        pose_shifted_moods = [
            m for m in ("thinking", "happy", "sleepy", "alert") if m in states_map
        ]
    elif mode == "chibi":
        pose_shifted_moods = [
            m for m in ("thinking", "working", "happy", "sleepy", "alert") if m in states_map
        ]
    else:
        pose_shifted_moods = []

    _write_manifest(pack_dir, name, states_map, pose_shifted_moods=pose_shifted_moods)
    return generated, manifest_path


def main():
    parser = argparse.ArgumentParser(
        description="Generate and style-steer PNGTuber character packs with Nano Banana 3."
    )
    parser.add_argument("--out", help="Output directory for --only-base")
    parser.add_argument(
        "--preset",
        choices=sorted(CHARACTER_PRESETS.keys()),
        help="Starter character preset prompt",
    )
    parser.add_argument("--prompt", help="Custom prompt for --only-base")
    parser.add_argument("--name", help="Display name in character.json")
    parser.add_argument("--model", default="gemini-nano-banana-3", help="Gemini image model ID")
    parser.add_argument("--size", type=int, default=512, help="Output PNG pixel size (default 512)")

    parser.add_argument(
        "--ref",
        action="append",
        default=[],
        help="Character identity reference image file or folder (repeatable)",
    )
    parser.add_argument(
        "--style-ref",
        action="append",
        default=[],
        help="Art style / texture reference image file or folder (repeatable)",
    )
    parser.add_argument(
        "--max-refs",
        type=int,
        default=4,
        help="Max character reference images to attach (default 4)",
    )
    parser.add_argument(
        "--max-style-refs",
        type=int,
        default=3,
        help="Max style reference images to attach (default 3)",
    )

    parser.add_argument("--only-base", action="store_true", help="Generate only idle.png + character.json")
    parser.add_argument("--edit", help="Edit instruction to steer an existing --from-base sprite")
    parser.add_argument(
        "--generate-expressions",
        action="store_true",
        help="Generate pose-locked expression frames from --from-base",
    )
    parser.add_argument("--from-base", help="Path to existing base idle.png")
    parser.add_argument(
        "--states",
        default="blink,talk,thinking,happy,sleepy,alert",
        help="Comma-separated expressions to generate",
    )
    parser.add_argument(
        "--pose-mode",
        choices=["hybrid", "locked", "chibi"],
        default="hybrid",
        help="Expression framing mode: hybrid (locked idle/blink/talk, natural pose shifts on moods), locked, or chibi",
    )
    parser.add_argument(
        "--extra-style-note",
        default="",
        help="Extra style/detail lock instruction appended to every expression prompt",
    )
    parser.add_argument(
        "--state-prompt",
        action="append",
        default=[],
        help="Override prompt for a specific state (STATE=PROMPT, repeatable)",
    )
    parser.add_argument(
        "--postprocess",
        choices=["none", "zine"],
        default="none",
        help="Optional local PIL/numpy patina pass after generation/editing",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="Parallel worker threads for --generate-expressions (default 4)",
    )
    args = parser.parse_args()

    cfg = load_config()
    api_key = get_api_key(cfg, "gemini")
    if not api_key:
        print("Missing Gemini API key (set GEMINI_API_KEY or save in config).", file=sys.stderr)
        return 1

    if args.only_base:
        if not args.out:
            parser.error("--only-base requires --out <dir>")
        preset_info = CHARACTER_PRESETS.get(args.preset) if args.preset else None
        prompt = (args.prompt or (preset_info["prompt"] if preset_info else "")).strip()
        if not prompt:
            parser.error("--only-base requires --preset or --prompt")
        name = args.name or (preset_info["name"] if preset_info else Path(args.out).name)
        idle_path, manifest_path = generate_base_sprite(
            out_dir=args.out,
            prompt=prompt,
            name=name,
            api_key=api_key,
            model=args.model,
            size=args.size,
            ref_paths=args.ref,
            style_ref_paths=args.style_ref,
            max_refs=args.max_refs,
            max_style_refs=args.max_style_refs,
            log_fn=print,
            postprocess=args.postprocess,
        )
        print(f"Generated base sprite: {idle_path}\nManifest: {manifest_path}")
        return 0

    if args.edit:
        if not args.from_base:
            parser.error("--edit requires --from-base <path/to/idle.png>")
        out_path, backup = edit_base_sprite(
            base_path=args.from_base,
            instruction=args.edit,
            api_key=api_key,
            model=args.model,
            size=args.size,
            ref_paths=args.ref,
            max_refs=args.max_refs,
            postprocess=args.postprocess,
        )
        print(f"Updated sprite: {out_path} (previous backed up to {backup})")
        return 0

    if args.generate_expressions:
        if not args.from_base:
            parser.error("--generate-expressions requires --from-base <path/to/idle.png>")
        states = [s.strip() for s in args.states.split(",") if s.strip()]
        state_prompts = {}
        for item in args.state_prompt:
            k, sep, v = str(item).partition("=")
            if sep and k.strip() and v.strip():
                state_prompts[k.strip().lower()] = v.strip()
        generated, manifest_path = generate_pose_locked_expressions(
            base_path=args.from_base,
            states=states,
            api_key=api_key,
            model=args.model,
            size=args.size,
            postprocess=args.postprocess,
            pose_mode=args.pose_mode,
            extra_style_note=args.extra_style_note,
            state_prompts=state_prompts,
            workers=args.workers,
        )
        print(f"Generated {len(generated)} expression(s); updated {manifest_path}")
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
