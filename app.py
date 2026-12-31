"""Direct browser interface for the Personal AI Assistant.

Run with ``streamlit run app.py``. The default mock provider stays offline and
is labeled as a demo; V8 uses the configured OpenAI provider.
"""

from __future__ import annotations

import json
import os

import streamlit as st

from personal_ai.assistant import Assistant
from personal_ai.director import direct as _direct
from personal_ai.providers import ProviderNotConfigured
from personal_ai.permissions import ApprovalRequired, PermissionDenied, PermissionManager
from personal_ai.auth import (authenticated_user_id as _authenticated_user_id,
                              configured as _auth_configured,
                              sign_up as _sign_up, sign_in as _sign_in,
                              is_admin as _is_admin,
                              user_id_from_response as _uid_from_res)
from personal_ai.supabase_store import SupabaseStoreError


def _session_user_id() -> str:
    """Identity from an authenticated Supabase session or verified admin login."""
    return _authenticated_user_id(
        st.session_state.get("user"),
        admin_ok=bool(st.session_state.get("admin_ok")),
    )

st.set_page_config(page_title="Empire's Personal AI", page_icon="🧠")

# Streamlit Cloud secrets -> environment (server-side only). The Supabase
# service-role key is deliberately NOT loaded here: it is unused by this app
# and must never reach client/mobile code.
for _key in ("PA_PROVIDER", "PA_MODEL", "OPENROUTER_API_KEY", "OPENAI_API_KEY", "FISH_API_KEY", "FISH_REFERENCE_ID", "SUPABASE_URL", "SUPABASE_ANON_KEY", "ADMIN_EMAIL", "ADMIN_PASSWORD", "ADMIN_PASSWORD_HASH"):
    try:
        if _key in st.secrets and not os.environ.get(_key):
            os.environ[_key] = str(st.secrets[_key])
    except Exception:
        pass

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;600;800&family=Space+Grotesk:wght@500;700&display=swap');
html,body,[class*="css"]{font-family:'Inter',sans-serif}
h1,h2,h3{font-family:'Space Grotesk',sans-serif}
.hero{padding:2rem;border-radius:24px;background:linear-gradient(135deg,#111827,#312e81,#0ea5e9);color:white;margin-bottom:1rem}
.hero h1{font-size:2.6rem;margin:0}
.hero p{opacity:.9;font-size:1.05rem}
.badge{display:inline-block;padding:.35rem .8rem;border-radius:999px;background:rgba(255,255,255,.18);margin-right:.4rem}
</style>
""", unsafe_allow_html=True)


# Separate Admin Sign In page: ?admin=1 (sign-in only, no sign-up)
if st.query_params.get("admin")=="1" and not st.session_state.get("admin_ok"):
    st.markdown("## 👑 Admin Sign In")
    _ae=st.text_input("Admin email"); _apw=st.text_input("Admin password",type="password")
    if st.button("Sign In as Admin",type="primary"):
        import os as _osA, hashlib as _hlA
        if _ae.lower()==_osA.environ.get("ADMIN_EMAIL","muskbillboard@gmail.com").lower() and ((_osA.environ.get("ADMIN_PASSWORD_HASH") and _hlA.sha256(_apw.encode()).hexdigest()==_osA.environ.get("ADMIN_PASSWORD_HASH")) or (_osA.environ.get("ADMIN_PASSWORD") and _apw==_osA.environ.get("ADMIN_PASSWORD"))):
            st.session_state.admin_ok=True; st.session_state.user={"id":"admin:"+_ae.strip().lower(),"email":_ae,"admin":True}; st.rerun()
        else: st.error("Wrong admin credentials.")
    st.stop()

# Landing + auth gate. Browser accounts require a real Supabase auth session.
# Drop stale sessions created by the former email-only local sign-in path.
if "user" in st.session_state and not _session_user_id():
    _stale_assistant = st.session_state.pop("assistant", None)
    if _stale_assistant is not None:
        _stale_assistant.store.close()
    st.session_state.pop("assistant_user_id", None)
    st.session_state.pop("user", None)
    st.session_state.pop("admin_ok", None)
if "user" not in st.session_state and st.session_state.get("show_auth"):
    st.markdown("# Musk's Personal AI Assistant")
    st.markdown("## Sign In / Sign Up")
    _mode=st.radio("Account",["Sign In","Sign Up"],horizontal=True)
    _email=st.text_input("Email"); _pw=st.text_input("Password",type="password")
    if st.button("Enter Dashboard",type="primary"):
        if not _email or not _pw: st.error("Enter email and password.")
        elif not _auth_configured():
            st.error("Secure account sign-in is unavailable. The owner must configure Supabase Auth.")
        else:
            try:
                _res=_sign_up(_email,_pw) if _mode=="Sign Up" else _sign_in(_email,_pw)
                _uid=_uid_from_res(_res)
                _token=_res.get("access_token","") if isinstance(_res,dict) else ""
                if not _uid:
                    st.error("Supabase did not return an authenticated user id. No session was created.")
                elif not _token:
                    if _mode == "Sign Up":
                        st.success("Account created. Confirm your email, then sign in to continue.")
                    else:
                        st.error("Supabase did not return an active sign-in session.")
                else:
                    st.session_state.user={"id":_uid,"email":_email,"admin":_is_admin(_email),"token":_token,"refresh_token":_res.get("refresh_token", ""),"expires_at":_res.get("expires_at")}; st.rerun()
            except Exception as e: st.error(f"Auth error: {e}")
    if st.button("← Back to landing"):
        st.session_state.show_auth=False; st.rerun()
    st.stop()
if "user" not in st.session_state:

    st.markdown("""<style>
    @import url('https://fonts.googleapis.com/css2?family=Fraunces:ital,opsz,wght@0,9..144,600;0,9..144,700;1,9..144,600&family=Manrope:wght@400;600;700;800&family=Space+Grotesk:wght@500;700&display=swap');
    /* Figma direction: futuristic cosmic wallpaper, glass, premium type — landing only */
    .stApp{color:#fff8ec;font-family:Manrope,sans-serif;background:
      radial-gradient(900px 520px at 85% -10%,rgba(246,193,119,.38),transparent 60%),
      radial-gradient(800px 600px at -10% 20%,rgba(124,77,255,.45),transparent 62%),
      radial-gradient(700px 500px at 50% 110%,rgba(255,110,199,.22),transparent 60%),
      linear-gradient(160deg,#12071f 0%,#241040 48%,#0d0a1f 100%);background-attachment:fixed}
    .stApp:before{content:"";position:fixed;inset:0;pointer-events:none;opacity:.55;
      background-image:radial-gradient(2px 2px at 12% 22%,#fff,transparent),radial-gradient(1.5px 1.5px at 78% 14%,#ffe9c7,transparent),radial-gradient(2px 2px at 64% 68%,#fff,transparent),radial-gradient(1.5px 1.5px at 28% 82%,#d9c7ff,transparent),radial-gradient(1.5px 1.5px at 92% 48%,#fff,transparent);animation:twinkle 4s ease-in-out infinite alternate}
    @keyframes twinkle{from{opacity:.35}to{opacity:.75}}
    h1,h2,h3{font-family:Fraunces,serif!important;color:#fff8ec!important;letter-spacing:-.01em}
    .block-container{position:relative;z-index:1}
    .landing-hero{position:relative;overflow:hidden;border-radius:32px;padding:38px 36px;margin:8px 0 18px;
      background:linear-gradient(135deg,rgba(255,255,255,.14),rgba(255,255,255,.05));border:1px solid rgba(255,233,199,.35);
      box-shadow:0 24px 60px rgba(0,0,0,.45),inset 0 1px 0 rgba(255,255,255,.25);backdrop-filter:blur(14px);animation:fadeUp .9s ease both}
    .landing-hero>*{position:relative;z-index:1}
    .landing-hero:after{content:"";position:absolute;z-index:0;pointer-events:none;width:340px;height:340px;border-radius:50%;right:-170px;top:-190px;
      background:radial-gradient(circle,rgba(246,193,119,.32),transparent 68%);animation:floaty 6s ease-in-out infinite}
    .landing-kicker{font-family:'Space Grotesk',sans-serif;letter-spacing:.24em;font-weight:700;font-size:.78rem;color:#ffe9c7}
    .landing-title{font-family:Fraunces,serif;font-size:3.6rem;line-height:1.02;margin:.5rem 0;font-weight:700;
      background:linear-gradient(95deg,#fff8ec 10%,#f6c177 45%,#d9c7ff 80%);-webkit-background-clip:text;background-clip:text;color:transparent}
    .landing-sub{font-size:1.12rem;line-height:1.6;color:rgba(255,248,236,.92);max-width:640px}
    .landing-sub em{color:#ffe9c7}
    .easy-steps{display:flex;gap:10px;flex-wrap:wrap;margin-top:20px;position:relative;z-index:1}
    .easy-step{flex:1 1 160px;background:rgba(18,7,31,.42);border:1px solid rgba(255,255,255,.18);border-radius:18px;padding:14px 16px;animation:fadeUp .9s ease both;transition:transform .25s ease,border-color .25s ease}
    .easy-step:hover{transform:translateY(-4px);border-color:rgba(246,193,119,.7)}
    .easy-step b{display:inline-flex;width:28px;height:28px;border-radius:50%;align-items:center;justify-content:center;background:linear-gradient(135deg,#f6c177,#ff8fb3);color:#241040;margin-bottom:8px}
    .easy-step span{display:block;font-weight:800}.easy-step small{color:rgba(255,248,236,.82);line-height:1.45}
    .landing-video{border-radius:28px;box-shadow:0 24px 60px rgba(0,0,0,.5),0 0 0 1px rgba(255,233,199,.35),0 0 44px rgba(124,77,255,.35);animation:fadeUp 1s .15s ease both}
    .codex-card{background:rgba(255,255,255,.09);border:1px solid rgba(255,255,255,.18);border-radius:24px;padding:22px;margin:12px 0;box-shadow:0 14px 36px rgba(0,0,0,.35);backdrop-filter:blur(12px);animation:fadeUp .9s ease both;transition:transform .25s ease}
    .codex-card:hover{transform:translateY(-3px)}
    .skeleton{height:18px;border-radius:999px;background:linear-gradient(90deg,rgba(255,255,255,.12),rgba(255,233,199,.45),rgba(255,255,255,.12));background-size:200% 100%;animation:shimmer 1.6s infinite;margin:8px 0}
    @keyframes shimmer{to{background-position:-200% 0}} @keyframes floaty{0%,100%{transform:translateY(0)}50%{transform:translateY(-12px)}}
    @keyframes fadeUp{from{opacity:0;transform:translateY(24px)}to{opacity:1;transform:none}}
    .motion-text{display:inline-block;animation:floaty 3.5s ease-in-out infinite}
    .stButton>button{border-radius:999px!important;font-weight:800!important;font-family:Manrope,sans-serif!important;transition:transform .2s ease,box-shadow .2s ease!important}
    .stButton>button:hover{transform:translateY(-2px)}
    .stButton>button[kind="primary"]{background:linear-gradient(95deg,#f6c177,#ff8fb3,#7c4dff)!important;border:none!important;color:#1c0b33!important;box-shadow:0 12px 30px rgba(246,193,119,.35)!important;padding:.8rem 1.4rem!important;font-size:1.05rem!important}
    [data-testid="stCaptionContainer"]{color:rgba(255,248,236,.85)!important}
    /* Dropdown buttons/menus (pure CSS details/summary — no JS) */
    .landing-nav{position:relative;z-index:80;overflow:visible;display:flex;align-items:center;column-gap:8px;row-gap:10px;flex-wrap:wrap;margin:2px 0 16px;animation:fadeUp .7s ease both}
    div[data-testid="stMarkdownContainer"]:has(.landing-nav){position:relative;z-index:80;overflow:visible}
    div[data-testid="stElementContainer"]:has(.landing-nav){position:relative;z-index:80;overflow:visible}
    .nav-brand{font-family:'Space Grotesk',sans-serif;font-weight:700;letter-spacing:.14em;color:#ffe9c7;margin-right:auto;flex:1 1 190px;min-width:170px}
    .dropdown{position:relative;flex:0 0 auto;z-index:1}
    .dropdown[open]{z-index:90}
    .dropdown summary{list-style:none;cursor:pointer;user-select:none}
    .dropdown summary::-webkit-details-marker{display:none}
    .drop-btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;white-space:nowrap;box-sizing:border-box;padding:.55rem .9rem;border-radius:999px;font-weight:800;font-size:.92rem;color:#fff8ec;
      background:rgba(255,255,255,.10);border:1px solid rgba(255,233,199,.40);backdrop-filter:blur(10px);transition:transform .2s ease,background .2s ease,border-color .2s ease}
    .drop-btn:hover{transform:translateY(-2px);background:rgba(255,255,255,.18);border-color:rgba(246,193,119,.8)}
    .dropdown[open] .drop-btn{background:linear-gradient(95deg,#f6c177,#ff8fb3);color:#241040;border-color:transparent}
    .drop-arrow{display:inline-block;transition:transform .25s ease}
    .dropdown[open] .drop-arrow{transform:rotate(180deg)}
    .drop-menu{position:absolute;top:calc(100% + 10px);right:0;z-index:100;width:min(272px,calc(100vw - 32px));box-sizing:border-box;padding:10px;border-radius:20px;
      background:rgba(28,11,51,.96);border:1px solid rgba(255,233,199,.35);box-shadow:0 22px 50px rgba(0,0,0,.55);backdrop-filter:blur(16px);
      animation:dropIn .28s ease both}
    @keyframes dropIn{from{opacity:0;transform:translateY(-8px) scale(.98)}to{opacity:1;transform:none}}
    .drop-item{padding:10px 12px;border-radius:14px;transition:background .2s ease}
    .drop-item:hover{background:rgba(255,255,255,.09)}
    .drop-item b{display:block;color:#fff8ec;font-size:.95rem}
    .drop-item small{color:rgba(255,248,236,.78);line-height:1.45}
    /* Heading layout + motion font: staggered words, flowing gradient, weight pulse, sweep line */
    .motion-font .word{display:inline-block;background:linear-gradient(95deg,#fff8ec,#f6c177 40%,#ff8fb3 70%,#d9c7ff);background-size:220% 100%;
      -webkit-background-clip:text;background-clip:text;color:transparent;animation:wordRise .85s ease both,gradientFlow 7s ease-in-out infinite alternate}
    .motion-font em.word{font-style:italic}
    @keyframes wordRise{from{opacity:0;transform:translateY(26px) rotate(1.5deg)}to{opacity:1;transform:none}}
    @keyframes gradientFlow{from{background-position:0% 50%}to{background-position:100% 50%}}
    .main-heading{font-family:Fraunces,serif;font-weight:700;font-size:3rem;line-height:1.08;text-align:center;margin:22px 0 8px;letter-spacing:-.01em;
      animation:fadeUp .9s ease both}
    .heading-line{display:block;width:180px;height:4px;margin:14px auto 0;border-radius:999px;
      background:linear-gradient(90deg,transparent,#f6c177,#ff8fb3,#7c4dff,transparent);background-size:200% 100%;animation:gradientFlow 4s ease-in-out infinite alternate}
    .template-preview{animation:fadeUp .6s ease both}
    [data-testid="stSelectbox"] label{color:#ffe9c7!important;font-weight:800}

    .info-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:14px;margin:14px 0}
    .info-card{background:rgba(255,255,255,.09);border:1px solid rgba(255,255,255,.18);border-radius:24px;padding:22px;box-shadow:0 14px 36px rgba(0,0,0,.35);backdrop-filter:blur(12px);animation:fadeUp .9s ease both;transition:transform .25s ease,border-color .25s ease}
    .info-card:hover{transform:translateY(-4px);border-color:rgba(246,193,119,.7)}
    .info-card h3{margin:.2rem 0}.info-card p,.info-card li{color:rgba(255,248,236,.9);line-height:1.55}
    .info-card ul{padding-left:1.1rem;margin:.5rem 0 0}
    .section-lead{color:rgba(255,248,236,.92);line-height:1.65;max-width:760px;font-size:1.05rem}
    .faq{margin:10px 0;border-radius:20px;background:rgba(255,255,255,.09);border:1px solid rgba(255,233,199,.30);backdrop-filter:blur(12px);overflow:hidden;animation:fadeUp .8s ease both}
    .faq summary{list-style:none;cursor:pointer;user-select:none;padding:18px 20px;font-weight:800;display:flex;justify-content:space-between;gap:12px}
    .faq summary::-webkit-details-marker{display:none}
    .faq .faq-arrow{transition:transform .25s ease;color:#ffe9c7}
    .faq[open] .faq-arrow{transform:rotate(180deg)}
    .faq[open] summary{background:linear-gradient(95deg,rgba(246,193,119,.28),rgba(255,143,179,.20))}
    .faq-body{padding:0 20px 18px;color:rgba(255,248,236,.92);line-height:1.65}
    .example-chip{display:inline-block;margin:4px;padding:.5rem .9rem;border-radius:999px;background:rgba(18,7,31,.45);border:1px solid rgba(255,255,255,.22);font-weight:700}
    .brand-logo{display:inline-flex;align-items:center;gap:10px}
    .logo-mark{width:42px;height:42px;border-radius:14px;display:inline-flex;align-items:center;justify-content:center;font-size:1.35rem;color:#241040;background:linear-gradient(135deg,#ffe9c7,#f6c177 45%,#ff8fb3);box-shadow:0 8px 22px rgba(246,193,119,.45),inset 0 1px 0 rgba(255,255,255,.7);animation:floaty 4s ease-in-out infinite}
    .logo-word{font-family:Fraunces,serif;font-size:1.25rem;font-weight:700;background:linear-gradient(95deg,#fff8ec,#f6c177,#ff8fb3);-webkit-background-clip:text;background-clip:text;color:transparent}
    .logo-sub{display:block;font-family:'Space Grotesk',sans-serif;font-size:.62rem;letter-spacing:.28em;color:rgba(255,233,199,.9)}
    @media(max-width:640px){.landing-hero{padding:24px 20px;border-radius:24px}.landing-hero:after{width:170px;height:170px;right:-95px;top:-95px;opacity:.55}.landing-title{font-size:2.25rem}.landing-sub{font-size:1rem}.easy-step{flex-basis:100%}.block-container{padding:1rem .8rem!important}h1{font-size:2rem!important}.main-heading{font-size:2rem}.landing-nav{column-gap:8px;row-gap:8px}.nav-brand{flex:1 1 100%;width:100%;margin:0 0 2px}.dropdown{flex:1 1 calc(50% - 8px);min-width:0}.drop-btn{width:100%;padding:.6rem .5rem;font-size:.88rem}.drop-menu{right:auto;left:0;width:min(280px,calc(100vw - 28px))}.landing-nav .dropdown:nth-child(odd) .drop-menu{right:0;left:auto}}
    @media(min-width:641px) and (max-width:1024px){.landing-hero{padding:32px}.landing-title{font-size:3rem}.block-container{max-width:860px}h1{font-size:2.7rem!important}}
    @media(min-width:1025px){.block-container{max-width:1020px}.landing-title{font-size:3.9rem}h1{font-size:3.4rem!important}}
    @media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
    </style>""", unsafe_allow_html=True)
    st.markdown("""<style>
    /* Personal AI by TYWISE: warm, restrained landing palette */
    .stApp{background:#080807;color:#f6f0e4;background-image:radial-gradient(ellipse 70% 34% at 92% 0%,rgba(194,151,82,.19),transparent 72%),radial-gradient(ellipse 46% 28% at 5% 36%,rgba(133,78,133,.11),transparent 72%);background-attachment:fixed}
    .stApp:before{opacity:.18}
    .block-container{max-width:1180px!important;padding:1rem clamp(1rem,4vw,3.5rem) 4rem!important}
    h1,h2,h3{color:#fbf4e7!important}
    .landing-nav{padding:10px 0 22px;border-bottom:1px solid rgba(240,222,186,.14);margin-bottom:28px}
    .nav-brand{letter-spacing:0;color:#f8e9c8}
    .logo-mark{background:linear-gradient(135deg,#f7dfad,#c99b56 58%,#e8a0a8);box-shadow:0 7px 25px rgba(201,155,86,.22);animation:none}
    .logo-word{background:linear-gradient(95deg,#fff7e8,#e8c990);-webkit-background-clip:text;background-clip:text}
    .logo-sub{color:#c9b897}
    .drop-btn{background:#171613;border-color:rgba(228,207,166,.2);font-weight:600}
    .drop-menu{background:rgba(20,19,17,.98);border-color:rgba(228,207,166,.22)}
    .landing-hero{display:grid;grid-template-columns:minmax(0,1.05fr) minmax(320px,.95fr);align-items:center;gap:28px;padding:clamp(25px,5vw,58px);border-radius:30px;background:linear-gradient(135deg,rgba(30,28,24,.96),rgba(13,13,12,.96));border:1px solid rgba(232,210,171,.19);box-shadow:0 30px 90px rgba(0,0,0,.36)}
    .landing-title{font-size:clamp(2.65rem,6vw,5rem);letter-spacing:-.045em;line-height:.98}
    .landing-kicker{color:#dfbd7a;letter-spacing:.17em}
    .landing-sub{font-size:clamp(1rem,1.6vw,1.2rem);max-width:570px;color:#d1c9b9}
    .easy-steps{gap:12px}.easy-step{background:#171614;border-color:rgba(232,210,171,.15);border-radius:18px}
    .easy-step b{background:linear-gradient(135deg,#f3d69d,#d6a75c);color:#17130d}
    .landing-visual{min-height:380px;position:relative;display:grid;place-items:center;border-radius:24px;overflow:hidden;background:radial-gradient(circle at 51% 48%,rgba(225,177,99,.22),transparent 28%),radial-gradient(circle at 50% 50%,#252018 0%,#151411 48%,#0e0e0d 75%);border:1px solid rgba(231,211,173,.16)}
    .landing-visual:before,.landing-visual:after{content:"";position:absolute;border:1px solid rgba(230,201,146,.22);border-radius:50%;width:270px;height:270px;box-shadow:0 0 60px rgba(203,157,88,.1)}
    .landing-visual:after{width:205px;height:205px;border-color:rgba(236,191,126,.3)}
    .visual-core{z-index:1;width:130px;height:130px;border-radius:38px;display:grid;place-items:center;font-size:3rem;color:#19140c;background:linear-gradient(145deg,#fff0ca,#cf9c51 65%,#d5849a);box-shadow:0 12px 65px rgba(224,173,95,.24);transform:rotate(-8deg)}
    .visual-orbit{position:absolute;color:#eddbb3;border:1px solid rgba(235,213,174,.22);background:rgba(21,20,17,.9);padding:11px 15px;border-radius:99px;font-size:.8rem;letter-spacing:.04em;box-shadow:0 12px 28px #0008}
    .visual-orbit.one{top:18%;left:9%}.visual-orbit.two{right:7%;top:28%}.visual-orbit.three{bottom:17%;left:14%}.visual-orbit.four{bottom:13%;right:10%}
    .main-heading{margin:32px auto 18px}.heading-line{background:linear-gradient(90deg,#c99b56,#f0c78b,#cf7f9a)}
    .landing-video{border:1px solid rgba(233,210,170,.22);box-shadow:0 24px 70px #0009}
    .codex-card,.info-card,.faq{background:#151513;border-color:rgba(235,218,185,.17);box-shadow:0 15px 40px #0005}
    .codex-card:hover,.info-card:hover{border-color:rgba(220,182,113,.5)}
    .section-lead,.info-card p,.info-card li,.faq-body{color:#d0cabc}
    .info-card{min-height:190px}.info-card h3{font-size:1.35rem}
    .example-chip{background:#171512;border-color:rgba(231,205,157,.25);color:#ead7b0}
    .stButton>button[kind="primary"]{background:linear-gradient(100deg,#dfb66f,#f0c996 55%,#d988a2)!important;color:#17120c!important;box-shadow:0 10px 32px rgba(213,169,98,.2)!important}
    .landing-extra{margin:52px 0;padding:clamp(22px,4vw,42px);border:1px solid rgba(229,208,169,.15);border-radius:26px;background:linear-gradient(135deg,rgba(27,25,21,.9),rgba(15,15,14,.8))}
    .landing-extra .eyebrow{font-size:.75rem;letter-spacing:.17em;color:#dabb7f;font-weight:800}
    .landing-extra h2{font-size:clamp(2rem,4vw,3rem);margin:.5rem 0 1rem}
    .landing-extra p{color:#cec6b6;line-height:1.7;max-width:760px}
    .landing-pill-row{display:flex;flex-wrap:wrap;gap:10px;margin-top:20px}
    .landing-pill{padding:10px 14px;border-radius:14px;background:#1c1a16;border:1px solid rgba(224,199,151,.16);color:#e8d9ba}
    .landing-footer{border-top:1px solid rgba(238,220,184,.15);padding:26px 2px 8px;color:#a9a293;display:flex;justify-content:space-between;gap:14px;flex-wrap:wrap}
    @media(max-width:760px){.landing-hero{grid-template-columns:1fr;padding:24px 20px}.landing-visual{min-height:290px}.visual-core{width:100px;height:100px}.visual-orbit{font-size:.7rem;padding:8px 10px}.landing-title{font-size:clamp(2.5rem,12vw,4rem)}.landing-nav{padding-bottom:15px}}
    </style>""", unsafe_allow_html=True)
    st.markdown('''<nav class="landing-nav" aria-label="Landing menu">
    <div class="nav-brand brand-logo"><span class="logo-mark">✦</span><span><span class="logo-word">Personal AI</span><span class="logo-sub">BY TYWISE</span></span></div>
    <details class="dropdown"><summary class="drop-btn">Explore <span class="drop-arrow">▾</span></summary><div class="drop-menu">
      <div class="drop-item"><b>🤖 AI Chat</b><small>Ask anything, plan, write and remember.</small></div>
      <div class="drop-item"><b>🎙️ Voice Studio</b><small>Emotion tags and natural voice notes.</small></div>
      <div class="drop-item"><b>💬 Reply for me</b><small>Paste-ready replies in your style.</small></div></div></details>
    <details class="dropdown"><summary class="drop-btn">Templates <span class="drop-arrow">▾</span></summary><div class="drop-menu">
      <div class="drop-item"><b>✦ Creators</b><small>Captions and replies in your style.</small></div>
      <div class="drop-item"><b>♫ Voice notes</b><small>Warm, expressive voice-note templates.</small></div>
      <div class="drop-item"><b>⌁ Everyday</b><small>Plans, writing and everyday replies.</small></div></div></details>
    <details class="dropdown"><summary class="drop-btn">Features <span class="drop-arrow">▾</span></summary><div class="drop-menu">
      <div class="drop-item"><b>🤖 AI Chat</b><small>Warm, human answers, plans and writing.</small></div>
      <div class="drop-item"><b>🧠 Memory</b><small>Say remember that… it learns your style.</small></div>
      <div class="drop-item"><b>✨ Smart replies</b><small>Natural replies in your style.</small></div></div></details>
    <details class="dropdown"><summary class="drop-btn">Voice <span class="drop-arrow">▾</span></summary><div class="drop-menu">
      <div class="drop-item"><b>🎙️ Voice Studio</b><small>Emotion tags, natural voice notes.</small></div>
      <div class="drop-item"><b>♫ Share as voice note</b><small>WhatsApp, Telegram, Signal, iMessage.</small></div>
      <div class="drop-item"><b>🔊 Speak latest reply</b><small>Hear any answer in voice.</small></div></div></details>
    <details class="dropdown"><summary class="drop-btn">Who it's for <span class="drop-arrow">▾</span></summary><div class="drop-menu">
      <div class="drop-item"><b>✦ Creators</b><small>Captions and replies in your voice.</small></div>
      <div class="drop-item"><b>💼 Business</b><small>Writing, plans and replies.</small></div>
      <div class="drop-item"><b>⌁ Everyday</b><small>Plans, writing, memory.</small></div></div></details>
        <details class="dropdown"><summary class="drop-btn">Help <span class="drop-arrow">▾</span></summary><div class="drop-menu">
      <div class="drop-item"><b>1 · Tap Get started</b><small>One tap below — no confusion.</small></div>
      <div class="drop-item"><b>2 · Sign in or sign up</b><small>Your own private dashboard.</small></div>
      <div class="drop-item"><b>3 · Chat &amp; create</b><small>Replies, plans and voice notes.</small></div></div></details>
    </nav>''', unsafe_allow_html=True)
    st.markdown('<div class="landing-hero"><div><div class="landing-kicker">● PERSONAL AI BY TYWISE</div><div class="landing-title motion-font">YOUR PERSONAL AI.<br><em>YOUR WAY.</em></div><p class="landing-sub">An AI that learns how you think, remembers what matters and understands how you communicate.</p><div class="easy-steps"><div class="easy-step"><b>1</b><span>Start a conversation</span><small>Bring a question, idea or draft.</small></div><div class="easy-step"><b>2</b><span>Make it personal</span><small>Teach it the details and tone you prefer.</small></div><div class="easy-step"><b>3</b><span>Create and share</span><small>Draft replies and make voice notes.</small></div></div></div><div class="landing-visual" aria-label="Abstract AI assistant illustration"><span class="visual-orbit one">✦ Personal memory</span><span class="visual-orbit two">⌁ AI chat</span><span class="visual-orbit three">♫ Voice Studio</span><span class="visual-orbit four">✧ Your style</span><div class="visual-core">✦</div></div></div>', unsafe_allow_html=True)
    _hero_start, _hero_explore = st.columns([1, 1], gap="small")
    if _hero_start.button("Get started ↗", type="primary", use_container_width=True, key="hero_get_started"):
        st.session_state.show_auth = True
        st.rerun()
    _hero_explore.markdown('<a class="drop-btn" href="#recommended" style="display:block;text-align:center;text-decoration:none;padding:.75rem 1rem">Explore features ↓</a>', unsafe_allow_html=True)
    st.markdown('<div class="main-heading motion-font" role="heading" aria-level="1"><span class="word" style="animation-delay:.05s">Musk\'s</span> <span class="word" style="animation-delay:.18s">Personal</span> <span class="word" style="animation-delay:.31s">AI</span> <span class="word" style="animation-delay:.44s">Assistant</span><span class="heading-line"></span></div>', unsafe_allow_html=True)
    import base64 as _b64
    try:
        _vid=_b64.b64encode(open("website/tywise-welcome.mp4","rb").read()).decode()
        st.markdown(f'<video class="landing-video" autoplay muted loop playsinline style="width:100%" src="data:video/mp4;base64,{_vid}"></video>', unsafe_allow_html=True)
    except Exception: pass
    st.caption("Hello, I'm Tywise, your personal AI assistant. I can help you with basically anything — just ask!")
    st.markdown('<div class="landing-extra"><span class="eyebrow">A PERSONAL INTELLIGENCE</span><h2>More context. Better help.</h2><p>TYWISE brings conversation and your saved preferences into one private workspace. Ask a question, work through an idea, or return to a conversation with details you chose to keep.</p><div class="landing-pill-row"><span class="landing-pill">✦ Thoughtful assistance</span><span class="landing-pill">⌁ Useful context</span><span class="landing-pill">◉ You stay in control</span></div></div>', unsafe_allow_html=True)
    st.markdown('<span id="recommended"></span>', unsafe_allow_html=True)
    st.markdown("## Recommended for you")
    _c1,_c2,_c3=st.columns(3)
    _c1.markdown('<div class="codex-card"><h3>✦ Creators</h3><p>Draft captions and replies in your style.</p></div>', unsafe_allow_html=True)
    _c2.markdown('<div class="codex-card"><h3>♫ Voice Studio</h3><p>Emotion, warmth, voice notes.</p></div>', unsafe_allow_html=True)
    _c3.markdown('<div class="codex-card"><h3>⌁ Everyday</h3><p>Plan, write and remember.</p></div>', unsafe_allow_html=True)
    st.write("🤖 AI chat with memory · 🎙️ Voice Studio with emotion tags and voice-note sharing")
    _templates={
        "✦ Creators — captions & replies": "Draft captions and paste-ready replies in your own style, ready to post.",
        "♫ Voice Studio — voice notes": "Paste a sentence, add emotion tags, generate a natural voice note to share.",
        "⌁ Everyday — plan & write": "Plan your day, write clearly, and remember what matters to you.",
        "💬 Messages — replies in your style": "Warm, natural replies ready to paste, in your own voice.",
    }
    _picked=st.selectbox("🎨 Choose a template to preview ▾", list(_templates), key="landing_template")
    st.markdown(f'<div class="codex-card template-preview"><h3>{_picked}</h3><p>{_templates[_picked]}</p><p><small>Tap Get started to use it in your dashboard.</small></p></div>', unsafe_allow_html=True)
    st.markdown("## What this app does")
    st.markdown('<p class="section-lead">Your own AI that learns how <em>you</em> talk. Chat with it, let it remember what matters, get replies ready to paste in your style, and turn any sentence into a natural, emotional voice note. One simple dashboard: <b>AI</b> and <b>Voice</b>, with memory and account in Settings.</p>', unsafe_allow_html=True)
    st.markdown("""<div class="info-grid">
    <div class="info-card"><h3>🤖 AI Chat</h3><p>Ask anything, get a warm human answer.</p><ul><li>Plan your day in clear steps</li><li>Write, rewrite, explain anything</li><li>Ideas for posts, business, life</li></ul></div>
    <div class="info-card"><h3>🎙️ Voice Studio</h3><p>Words into a voice note that sounds alive.</p><ul><li>Paste, tap Add Emotion Tags</li><li>Happy, calm, whispering, laughing</li><li>Share on WhatsApp, Telegram, more</li></ul></div>
    <div class="info-card"><h3>💬 Reply for me</h3><p>A reply ready to paste, in your style.</p><ul><li>Paste their last few messages</li><li>Tone: like you, warm, funny, short, professional</li><li>Copy, paste, send as yourself</li></ul></div>
    <div class="info-card"><h3>🧠 Memory</h3><p>Say remember that… it keeps it.</p><ul><li>Your style and preferences</li><li>Search memories in Settings</li><li>Forget anything, any time</li></ul></div>
    <div class="info-card"><h3>✨ Writing help</h3><p>Clear, warm words for any chat.</p><ul><li>Replies in your style</li><li>Captions, plans and ideas</li><li>Friends, work and new chats</li></ul></div>
    <div class="info-card"><h3>🎨 Templates</h3><p>Start fast, ready-made.</p><ul><li>Creators: captions, replies</li><li>Voice notes with emotion</li><li>Everyday: plans, writing</li></ul></div>
    </div>""", unsafe_allow_html=True)
    st.markdown('<div class="landing-extra"><span class="eyebrow">INTELLIGENCE · PERSONALITY · MEMORY</span><h2>Built around the way you think.</h2><p><b>Intelligence</b> helps you plan, write, explore and make sense of a problem. <b>Personality</b> lets you shape how your assistant communicates. <b>Memory</b> keeps the preferences and details you choose to save, with tools to review and forget them.</p><div class="landing-pill-row"><span class="landing-pill">01 &nbsp; Think together</span><span class="landing-pill">02 &nbsp; Set your tone</span><span class="landing-pill">03 &nbsp; Keep what matters</span></div></div>', unsafe_allow_html=True)
    st.markdown('<div class="landing-extra"><span class="eyebrow">YOUR CREATIVE WORKSPACE</span><h2>One Studio. Room to make more.</h2><p>Voice Studio is ready for expressive voice notes, with emotion tags and supported downloads. Reply Studio helps prepare a message in your style. Writing, image, video, research and planning tools are coming soon.</p><div class="landing-pill-row"><span class="landing-pill">♫ Voice Studio · Available</span><span class="landing-pill">✉ Reply Studio · Available</span><span class="landing-pill">✧ Writing · Coming soon</span><span class="landing-pill">▧ Image · Coming soon</span><span class="landing-pill">◫ Video · Coming soon</span><span class="landing-pill">⌕ Research · Coming soon</span></div></div>', unsafe_allow_html=True)
    st.markdown("## How it works")
    st.markdown("""<div class="easy-steps">
    <div class="easy-step"><b>1</b><span>Tap Get started</span><small>Button below → sign in / sign up.</small></div>
    <div class="easy-step"><b>2</b><span>Create account</span><small>Email + password, private dashboard.</small></div>
    <div class="easy-step"><b>3</b><span>Chat &amp; teach it</span><small>Say remember that… it learns you.</small></div>
    <div class="easy-step"><b>4</b><span>Create &amp; share</span><small>Replies to paste, voice notes to send.</small></div>
    </div>""", unsafe_allow_html=True)
    st.markdown("### Try saying…")
    _prompt_examples = ["Plan my day in 5 steps", "Write a caption in my style", "Remember that I like short, warm replies", "Help me write a warm reply"]
    _prompt_cols = st.columns(2)
    for _prompt_index, _prompt_example in enumerate(_prompt_examples):
        if _prompt_cols[_prompt_index % 2].button(_prompt_example, key=f"landing_prompt_{_prompt_index}", use_container_width=True):
            st.session_state.pending_prompt = _prompt_example
            st.session_state.show_auth = True
            st.rerun()
    st.markdown("## Who is it for?")
    st.markdown("""<div class="info-grid">
    <div class="info-card"><h3>✦ Creators</h3><p>Captions, replies, ideas in your voice.</p></div>
    <div class="info-card"><h3>💼 Business</h3><p>Writing, plans and replies for work.</p></div>
    <div class="info-card"><h3>⌁ Everyday</h3><p>Plans, writing, memory.</p></div>
    <div class="info-card"><h3>🎙️ Voice lovers</h3><p>Expressive voice notes, not plain text.</p></div>
    </div>""", unsafe_allow_html=True)
    st.markdown("## Questions? Tap to open ▾")
    for _q,_a in [
        ("What is this app?","Your personal AI: chat, memory, paste-ready replies, Voice Studio voice notes — one simple dashboard."),
        ("How do I start?","Tap Get started below, sign up, dashboard opens. Chat or tap a suggestion."),
        ("How does memory work?","Say remember that… in AI chat. Search/forget in Settings."),
        ("How do voice notes work?","Voice Studio: paste, Add Emotion Tags, Generate Voice, share in the right format."),
        ("What is Reply for me?","Paste their messages, pick tone, copy a reply in your style, send as yourself."),
        ("Can I connect my social accounts?","Social account connections are not available yet. You can download voice notes and share them from your preferred app."),
        ("Is my dashboard private?","Yes, your own account. Memory/backup/account in Settings."),
        ("Which templates?","Creators, Voice Studio, Everyday, Messages — preview above."),
    ]:
        st.markdown(f'<details class="faq"><summary>{_q}<span class="faq-arrow">▾</span></summary><div class="faq-body">{_a}</div></details>', unsafe_allow_html=True)
    st.markdown('<p class="section-lead" style="text-align:center;margin:18px auto 4px">Ready when you are — one tap and your personal AI is yours.</p>', unsafe_allow_html=True)
    if not st.session_state.get("show_auth"):
        if st.button("Get started ↗", type="primary", use_container_width=True):
            st.session_state.show_auth=True; st.rerun()
    st.markdown('<footer class="landing-footer"><span><b>Personal AI by TYWISE</b> · Your personal AI, your way.</span><span>Private by design · Memory you control</span></footer>', unsafe_allow_html=True)
    st.stop()

_auth_uid = _session_user_id()
if not _auth_uid:
    st.error("Your session has no trusted user identity. Sign in again to continue.")
    st.stop()

_existing_assistant = st.session_state.get("assistant")
if _existing_assistant is not None and st.session_state.get("assistant_user_id") != _auth_uid:
    _existing_assistant.store.close()
    st.session_state.pop("assistant", None)
    st.session_state.pop("assistant_user_id", None)

try:
    if "assistant" not in st.session_state:
        st.session_state.assistant = Assistant.from_env(
            user_id=_auth_uid, session=st.session_state.get("user"))
        st.session_state.assistant_user_id = _auth_uid
except (ProviderNotConfigured, SupabaseStoreError, ValueError) as exc:
    if isinstance(exc, ProviderNotConfigured):
        st.error("The selected provider is not configured yet.")
        st.write(str(exc))
        st.markdown("Set the selected provider and its key in Streamlit Secrets.")
    else:
        st.error("Assistant storage could not start.")
        st.write(str(exc))
        st.markdown("Check PA_STORE_BACKEND, SUPABASE_URL, SUPABASE_ANON_KEY, and the signed-in session.")
    st.stop()

assistant: Assistant = st.session_state.assistant
store = assistant.store
if assistant.permissions is None:
    from personal_ai.supabase_permissions import SupabasePermissionManager
    from personal_ai.supabase_store import SupabaseStore as _SupabaseStore
    assistant.permissions = (
        SupabasePermissionManager(store)
        if isinstance(store, _SupabaseStore) else PermissionManager(store))
assistant.user_id = _auth_uid


def _sensitive(action, fn, resource=None):
    """Sensitive operation gate using the authenticated session identity.

    Owner-configurable operational permissions only; no behavioural
    restrictions. With no owner rules configured this allows the action,
    preserving existing functionality. Normal chat never goes through here.
    """
    try:
        return assistant.execute_sensitive(action, fn, resource=resource)
    except ApprovalRequired:
        st.info("This action needs your approval first (owner permission rule).")
        return None
    except PermissionDenied:
        st.error("Blocked by your owner permission rule for this action.")
        return None

# ===== Customer dashboard (Canva-style) — landing/auth above unchanged =====
import html as _html
_user_email = str(st.session_state.get("user", {}).get("email", "friend"))
_user_name = _html.escape(_user_email.split("@")[0].replace(".", " ").replace("_", " ").title() or "Friend")
_initial = _html.escape((_user_name[:1] or "M").upper())
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Fraunces:ital,opsz,wght@0,9..144,700;1,9..144,600&family=Manrope:wght@400;600;700;800&display=swap');
.stApp{background:linear-gradient(180deg,#f7f5f0 0%,#fdf8ef 55%,#f3efff 100%);color:#1c1c1c;font-family:Manrope,sans-serif}
.stApp{background:radial-gradient(ellipse 70% 40% at 100% 0%,rgba(186,145,76,.12),transparent 70%),#090908;color:#eee7d9}
.block-container{max-width:1260px;padding:1.2rem clamp(1rem,3vw,2.4rem) 3rem}
h1,h2,h3{font-family:Fraunces,serif!important}
.dash-hero{position:relative;overflow:hidden;border-radius:28px;padding:30px 32px;margin:6px 0 18px;color:#fff;
 background:radial-gradient(circle at 88% 10%,rgba(207,162,89,.22),transparent 34%),linear-gradient(120deg,#201d17 0%,#151411 65%,#11100f 100%);border:1px solid rgba(226,203,162,.19);box-shadow:0 18px 50px rgba(0,0,0,.32);animation:fadeUp .8s ease both}
.dash-hero:before,.dash-hero:after{content:"";position:absolute;border-radius:50%;background:rgba(255,255,255,.22)}
.dash-hero:before{width:260px;height:260px;right:-70px;top:-110px}.dash-hero:after{width:150px;height:150px;right:110px;bottom:-90px}
.dash-hero small{letter-spacing:.22em;font-weight:800;opacity:.92}.dash-hero h1{color:#fff!important;margin:.25rem 0;font-size:2.5rem;line-height:1.05}
.dash-hero p{margin:0;opacity:.95;font-size:1.02rem;max-width:620px}
.avatar{width:58px;height:58px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:1.5rem;font-weight:800;color:#2b1055;
 background:linear-gradient(135deg,#ffe9c7,#f6c177);border:3px solid rgba(255,255,255,.85);margin-bottom:12px;position:relative;z-index:1}
.stat-card,.feature-card,.soft-card{background:#151513;color:#eee7d9;border-radius:22px;padding:20px 22px;box-shadow:0 10px 30px rgba(0,0,0,.2);border:1px solid rgba(231,211,173,.16);animation:fadeUp .8s ease both;height:100%}
.stat-card .num{font-family:Fraunces,serif;font-size:2rem;font-weight:700;line-height:1}
.stat-card .lbl{color:#6b6478;font-weight:700;margin-top:6px}
.stat-card h3{margin:.2rem 0}.stat-card p{color:#bdb6a9;margin:0 0 12px}
.placeholder-line{height:14px;border-radius:999px;margin:9px 0;background:linear-gradient(90deg,#efe9ff,#fff6e0,#dff7ec,#efe9ff);background-size:220% 100%;animation:shimmer 2.2s ease-in-out infinite}
.placeholder-line.short{width:58%}.placeholder-line.mid{width:82%}
@keyframes shimmer{0%{background-position:0% 0}50%{background-position:100% 0}100%{background-position:0% 0}}
.feature-card h3{margin:.2rem 0}.feature-card p{color:#5c556e;margin:0}
.pill{display:inline-block;padding:5px 12px;border-radius:999px;background:#24211c;color:#e4c991;font-weight:800;font-size:.8rem;margin-bottom:10px}
.pill.gold{background:#292318;color:#e9c681}.pill.mint{background:#19231d;color:#a8d1b1}
div[data-testid="stTabs"] button{font-weight:800;font-size:1rem}
.stButton>button{border-radius:999px!important;font-weight:800!important;padding:.55rem 1.2rem!important}
.stButton>button{background:#1b1a17!important;color:#eee7d9!important;border:1px solid rgba(230,210,172,.2)!important}
.stButton>button[kind="primary"]{background:linear-gradient(110deg,#d9ae68,#f0cc91 65%,#d78fa0)!important;border:none!important;color:#1c170f!important;box-shadow:0 8px 20px rgba(176,135,67,.2)}
div[data-testid="stChatMessage"]{background:#171614;border:1px solid rgba(231,211,173,.12);border-radius:20px;box-shadow:0 6px 18px rgba(0,0,0,.2);margin-bottom:10px}
div[data-testid="stSidebar"]{background:#11110f;border-right:1px solid rgba(230,210,172,.14)}
div[data-testid="stTabs"] button{color:#d6cdbd!important}
div[data-testid="stTabs"] button[aria-selected="true"]{color:#efcf91!important;border-bottom-color:#d8ae6d!important}
input,textarea,[data-baseweb="select"]>div{background:#171614!important;color:#f5eee1!important;border-color:rgba(231,211,173,.2)!important}
.home-action{background:#191815;border:1px solid rgba(228,207,166,.15);border-radius:18px;padding:18px 20px;margin:16px 0}
textarea,input{border-radius:16px!important}
@keyframes fadeUp{from{opacity:0;transform:translateY(18px)}to{opacity:1;transform:none}}
.dash-logo{display:flex;align-items:center;gap:12px;margin-bottom:14px;position:relative;z-index:1}.dash-logo-mark{width:54px;height:54px;border-radius:18px;display:flex;align-items:center;justify-content:center;font-size:1.7rem;color:#241040;background:linear-gradient(135deg,#ffe9c7,#f6c177 45%,#ff8fb3);box-shadow:0 10px 26px rgba(0,0,0,.28),inset 0 1px 0 rgba(255,255,255,.7);animation:floaty 4s ease-in-out infinite}.dash-logo-word{font-family:Fraunces,serif;font-size:1.45rem;font-weight:700;line-height:1}.dash-logo-sub{font-size:.65rem;letter-spacing:.28em;font-weight:800;opacity:.85}@keyframes floaty{0%,100%{transform:translateY(0)}50%{transform:translateY(-6px)}}
@media(max-width:640px){.dash-hero{padding:22px;border-radius:22px}.dash-hero h1{font-size:1.9rem}.block-container{padding:1rem .8rem}}
</style>""", unsafe_allow_html=True)

with st.sidebar:
    st.markdown('<div class="dash-logo"><span class="dash-logo-mark">✦</span><span><span class="dash-logo-word">Personal AI</span><br><span class="dash-logo-sub">BY TYWISE</span></span></div>', unsafe_allow_html=True)
    st.markdown(f'<div class="avatar">{_initial}</div>', unsafe_allow_html=True)
    st.markdown(f"### {_user_name}")
    st.caption(_user_email)
    st.markdown("🤖 **AI** · 🎙️ **Voice** · ⚙️ **Settings**")
    st.caption("Your memories, backup and account live in Settings.")
    if st.button("Sign out", use_container_width=True):
        _old_assistant = st.session_state.pop("assistant", None)
        if _old_assistant is not None:
            _old_assistant.store.close()
        for _k in ("user", "admin_ok", "view_as_customer"):
            st.session_state.pop(_k, None)
        st.session_state.pop("assistant_user_id", None)
        st.session_state.show_auth = False
        st.rerun()

st.markdown(f"""<div class="dash-hero"><div class="avatar">{_initial}</div>
<div class="dash-logo"><span class="dash-logo-mark">✦</span><span><span class="dash-logo-word">Personal AI</span><br><span class="dash-logo-sub">BY TYWISE · YOUR PERSONAL AI</span></span></div><h1>Welcome back, {_user_name}.</h1>
<p>Chat with TYWISE, draft replies in your voice, and turn any sentence into a warm voice note.</p></div>""", unsafe_allow_html=True)

_s1, _s2, _s3 = st.columns(3)
_s1.markdown('<div class="stat-card"><span class="pill">⌁ YOUR SPACE</span><h3>Conversations</h3><p>Return to your private conversation history and keep working through an idea.</p></div>', unsafe_allow_html=True)
_s2.markdown('<div class="stat-card"><span class="pill gold">✦ PERSONAL</span><h3>Memory &amp; style</h3><p>Review the preferences TYWISE remembers, or remove details whenever you choose.</p></div>', unsafe_allow_html=True)
_s3.markdown('<div class="stat-card"><span class="pill mint">◈ CREATE</span><h3>Your Studio</h3><p>Open Voice Studio or prepare a reply. New creative tools are clearly marked as they arrive.</p></div>', unsafe_allow_html=True)
st.write("")

def _fish_tts_raw(text, reference_id=None):
    import os, urllib.request, json
    key=os.environ.get("FISH_API_KEY","")
    if not key:
        return None
    ref=reference_id or os.environ.get("FISH_REFERENCE_ID","03397b4c4be74759b72533b663fbd001")
    req=urllib.request.Request("https://api.fish.audio/v1/tts",data=json.dumps({"text":text[:1000],"reference_id":ref}).encode(),headers={"Authorization":f"Bearer {key}","Content-Type":"application/json","model":"s3-pro-free"})
    with urllib.request.urlopen(req,timeout=60) as r:
        return r.read()

def fish_tts(text, reference_id=None):
    return _sensitive("tool.voice_generate",
                      lambda: _fish_tts_raw(text, reference_id))


_d1,_d2=st.columns(2)
_d1.markdown('<div class="feature-card"><span class="pill">START HERE</span><h3>🤖 Chat with TYWISE</h3><p>Ask anything, plan your day, or say “remember that…” and it learns you.</p></div>', unsafe_allow_html=True)
_d2.markdown('<div class="feature-card"><span class="pill gold">VOICE NOTES</span><h3>🎙️ Voice Studio</h3><p>Add emotion tags, generate a natural voice, share it as a voice note.</p></div>', unsafe_allow_html=True)
st.write("")
chat_tab, conversations_tab, studio_tab, voice_tab, backup_tab = st.tabs(["⌂ Home", "🤖 AI Assistant", "◷ Conversations", "✦ Studio", "⚙️ Settings"])
_tone_options = ["Like me", "Warm", "Funny", "Short", "Professional"]
if "default_reply_tone" not in st.session_state:
    st.session_state.default_reply_tone = "Like me"
with chat_tab:
    st.markdown("### Your personal workspace")
    _home_a, _home_b = st.columns(2)
    with _home_a:
        st.markdown('<div class="home-action"><span class="pill">AI ASSISTANT</span><h3>Think it through with TYWISE</h3><p>Ask a question, plan your day or get help finding the right words.</p></div>', unsafe_allow_html=True)
    with _home_b:
        st.markdown('<div class="home-action"><span class="pill gold">STUDIO</span><h3>Make something worth sharing</h3><p>Create a voice note or prepare a reply in your own style.</p></div>', unsafe_allow_html=True)
    _recent_home = store.recent_messages(limit=6)
    st.markdown("### Recent conversation activity")
    if _recent_home:
        for _entry in _recent_home[-4:]:
            st.markdown(f'<div class="home-action"><span class="pill">{_html.escape(str(_entry["role"]).upper())}</span><p>{_html.escape(str(_entry["content"])[:220])}</p></div>', unsafe_allow_html=True)
    else:
        st.caption("Your recent conversations will appear here after you start chatting.")
    st.markdown("### Projects")
    st.caption("Project spaces are coming soon. Your conversations and saved memories remain available in the meantime.")
with studio_tab:
    st.markdown("### Studio")
    st.markdown('<div class="home-action"><span class="pill gold">AVAILABLE NOW</span><h3>♫ Voice Studio</h3><p>Shape a written note with emotion tags, generate speech with your configured voice provider, and download supported voice note formats.</p></div>', unsafe_allow_html=True)
    _studio_cols = st.columns(2)
    for _col, _name, _desc in [(_studio_cols[0], "✉ Reply Studio", "Draft paste-ready replies in your selected tone."), (_studio_cols[1], "✧ Writing Studio", "A dedicated writing workspace for longer projects.")]:
        _col.markdown(f'<div class="home-action"><span class="pill">{_html.escape(_name.upper())}</span><h3>{_html.escape(_name)}</h3><p>{_html.escape(_desc)}</p></div>', unsafe_allow_html=True)
        _col.caption("Reply drafting is available from AI Assistant." if "Reply" in _name else "Coming soon")
    _coming_cols = st.columns(3)
    for _col, _label in zip(_coming_cols, ("▧ Image Studio", "◫ Video Studio", "⌕ Research & Planning")):
        _col.markdown(f'<div class="home-action"><span class="pill">COMING SOON</span><h3>{_html.escape(_label)}</h3><p>This tool is not available yet.</p></div>', unsafe_allow_html=True)
with conversations_tab:
    st.markdown("### Your conversations")
    st.caption("Recent messages from your private assistant history.")
    _conversation_entries = store.recent_messages(limit=50)
    if not _conversation_entries:
        st.info("No conversations yet. Start one in AI Assistant.")
    for _entry in _conversation_entries:
        with st.chat_message(_entry["role"]):
            st.write(_entry["content"])
with conversations_tab:
    st.markdown("#### ✨ Try one tap")
    if st.session_state.get("pending_prompt"):
        st.info(f"Ready to try: {st.session_state.pending_prompt}")
        if st.button("Send this example to TYWISE ↗", key="send_landing_example", type="primary"):
            assistant.chat(st.session_state.pop("pending_prompt"))
            st.rerun()
    _suggestions=["Plan my day in 5 steps","Write a caption in my style","Help me write a warm reply","Remember that I like short, warm replies"]
    _sc=st.columns(2)
    for _i,_sg in enumerate(_suggestions):
        if _sc[_i%2].button(_sg, key=f"suggest_{_i}", use_container_width=True):
            assistant.chat(_sg); st.rerun()
    with st.popover("💬 Reply for me — TYWISE"):
        _incoming=st.text_area("Paste the last few messages from them", height=120, key="reply_incoming")
        _tone=st.selectbox("Tone", ["Like me", "Warm", "Funny", "Short", "Professional"], index=_tone_options.index(st.session_state.get("default_reply_tone", "Like me")), key="reply_tone")
        if st.button("✨ Get reply ready to paste", type="primary"):
            if _incoming.strip():
                _r=assistant.chat(f"Write ONLY a reply I can paste, in my style, tone: {_tone}. Reply to these last messages:\n{_incoming}")
                st.session_state.reply_ready=_r.reply
        if st.session_state.get("reply_ready"):
            st.code(st.session_state.reply_ready, language=None)
            st.caption("Tap copy icon, paste in WhatsApp/Instagram/Messenger, send as you.")
with conversations_tab:
    if st.button("🔊 Speak latest reply"):
        _msgs=[m for m in store.recent_messages(limit=50) if m["role"]=="assistant"]
        if _msgs:
            _audio=fish_tts(_direct(_msgs[0]["content"], assistant.provider))
            if _audio: st.audio(_audio, format="audio/mp3")
            else: st.info("Add FISH_API_KEY in Streamlit Secrets first.")

with conversations_tab:
    for message in store.recent_messages(limit=50):
        with st.chat_message(message["role"]):
            st.write(message["content"])
    prompt = st.chat_input("Ask, or say 'remember that ...'")
    if prompt:
        result = assistant.chat(prompt)
        with st.chat_message("user"):
            st.write(prompt)
        with st.chat_message("assistant"):
            st.write(result.reply)
        st.rerun()

with voice_tab:
    st.markdown('<div class="soft-card"><span class="pill gold">🎙️ VOICE STUDIO</span><h3>Turn words into a voice note</h3><p><b>1</b> Paste your sentence &nbsp;→&nbsp; <b>2</b> Add emotion tags &nbsp;→&nbsp; <b>3</b> Generate &amp; share. Realistic, natural voice.</p></div>', unsafe_allow_html=True)
    st.write("")
    if "tts_text" not in st.session_state:
        st.session_state.tts_text = "Hello Musk, I am Empire's Personal AI."
    def _add_tags():
        st.session_state.tts_text=_direct(st.session_state.tts_text, assistant.provider)
    def _remove_tags():
        import re as _re
        st.session_state.tts_text=_re.sub(r'\[[^\]]+\]\s*','',st.session_state.tts_text)
    _tts_text = st.text_area("Paste your sentence", key="tts_text", height=140)
    _a,_b = st.columns(2)
    _a.button("✨ Add Emotion Tags", type="primary", on_click=_add_tags)
    _b.button("🧹 Remove emotion tags", on_click=_remove_tags)
    st.write("**Manual emotion**")
    _emotions=["happy","excited","calm","sad","angry","whispering","laughing","serious","surprised","confident","curious","sighing"]
    _cols=st.columns(4)
    for _i,_e in enumerate(_emotions):
        _cols[_i%4].button(f"[{_e}]", key=f"emo_{_e}", on_click=lambda e=_e: st.session_state.__setitem__("tts_text", f"[{e}] "+st.session_state.tts_text.lstrip()))
    st.caption("Tagged preview:"); st.code(st.session_state.tts_text)
    _voice_id = st.text_input("Voice / Reference ID", value="03397b4c4be74759b72533b663fbd001")
    _c1,_c2=st.columns(2); _c1.metric("Characters",len(st.session_state.tts_text)); _c2.metric("Voice","Fish Audio")
    if st.button("🎧 Generate Voice", type="primary"):
        if not st.session_state.tts_text.strip(): st.warning("Enter text first.")
        else:
            try:
                with st.spinner("Generating voice..."):
                    _audio=fish_tts(st.session_state.tts_text.strip(), _voice_id.strip())
                if _audio:
                    st.session_state.voice_audio=_audio
                else: st.info('Add FISH_API_KEY in Streamlit Secrets to enable voice.')
            except Exception as e: st.error(f"Fish Audio error: {e}")
    _audio=st.session_state.get("voice_audio")
    if _audio:
        st.success("Voice ready"); st.audio(_audio,format="audio/mp3")
        st.download_button("⬇️ Download MP3",_audio,file_name="voice message.mp3",mime="audio/mpeg")
        import subprocess as _sp
        def _conv(args):
            try: return _sp.run(["ffmpeg","-y","-i","pipe:0"]+args+["pipe:1"],input=_audio,capture_output=True,timeout=60).stdout
            except Exception: return b""
        _opus=_conv(["-ac","1","-ar","48000","-ac","1","-ar","48000","-c:a","libopus","-b:a","32k","-f","ogg"])
        _m4a=_conv(["-ac","1","-c:a","aac","-b:a","64k","-f","ipod"])
        st.write("**Send as voice note**")
        if _opus:
            st.download_button("📱 WhatsApp — send as voice message",_opus,file_name="voice message.opus",mime="audio/ogg")
            st.download_button("✈️ Telegram — send as voice message",_opus,file_name="voice message.ogg",mime="audio/ogg")
            st.download_button("🎮 Discord voice note (.ogg)",_opus,file_name="voice message.ogg",mime="audio/ogg")
        if _m4a:
            st.download_button("Signal / iMessage / Messenger (.m4a)",_m4a,file_name="voice message.m4a",mime="audio/mp4")
        st.write("**Discord**")
        _webhook=st.text_input("Discord webhook link", type="password", key="discord_webhook", help="Discord channel → Edit Channel → Integrations → Webhooks → Copy Webhook URL. Paste it here once per session; it is not saved in code.")
        if st.button("🎙️ Send to Discord as voice note", type="primary"):
            if not _webhook.strip(): st.warning("Paste your Discord webhook link first.")
            elif not _opus: st.error("Voice-note conversion failed.")
            else:
                try:
                    import base64 as _b64, json as _json, struct as _struct, urllib.request as _req, uuid as _uuid
                    _pcm=_sp.run(["ffmpeg","-y","-i","pipe:0","-ac","1","-ar","8000","-f","s16le","pipe:1"],input=_audio,capture_output=True,timeout=60).stdout
                    _samples=_struct.unpack("<%dh"%(len(_pcm)//2),_pcm) if len(_pcm)>=2 else ()
                    _duration=max(1.0,len(_samples)/8000.0)
                    _bars=64; _wave=bytearray()
                    for _i in range(_bars):
                        _chunk=_samples[_i*len(_samples)//_bars:(_i+1)*len(_samples)//_bars] or (0,)
                        _wave.append(min(255,int(max(abs(_x) for _x in _chunk)/32768*255)))
                    _payload={"flags":8192,"attachments":[{"id":0,"filename":"voice message.ogg","duration_secs":round(_duration,2),"waveform":_b64.b64encode(bytes(_wave)).decode()}]}
                    _boundary="----"+_uuid.uuid4().hex
                    _body=(f"--{_boundary}\r\nContent-Disposition: form-data; name=\"payload_json\"\r\nContent-Type: application/json\r\n\r\n"+_json.dumps(_payload)+f"\r\n--{_boundary}\r\nContent-Disposition: form-data; name=\"files[0]\"; filename=\"voice message.ogg\"\r\nContent-Type: audio/ogg\r\n\r\n").encode()+_opus+f"\r\n--{_boundary}--\r\n".encode()
                    _request=_req.Request(_webhook.strip(),data=_body,headers={"Content-Type":f"multipart/form-data; boundary={_boundary}"},method="POST")
                    with _req.urlopen(_request,timeout=30) as _resp:
                        if _resp.status in (200,204): st.success("Sent to Discord as a voice note — no filename showing.")
                        else: st.error(f"Discord returned {_resp.status}.")
                except Exception as e: st.error(f"Discord send failed: {e}")
        st.caption("Instagram, Facebook, X: no external voice-note import — share via app recording or waveform video/file. Messenger may show audio clip/file.")

with backup_tab:
    st.markdown('<div class="soft-card"><span class="pill">⚙️ SETTINGS</span><h3>Your preferences and account</h3><p>Review personal memory, set a reply tone, manage privacy controls and account exports.</p></div>', unsafe_allow_html=True)
    st.write("")
    st.markdown("### 👤 Personal profile")
    _profile_col1, _profile_col2 = st.columns(2)
    _profile_col1.text_input("Signed-in email", value=_user_email, disabled=True, key="profile_email_readonly")
    _profile_col2.caption("Your profile is tied to this authenticated account. Account changes are managed by the configured sign-in provider.")
    st.markdown("### ✨ Assistant personality & communication")
    st.selectbox("Default reply tone", _tone_options, key="default_reply_tone", help="Used as the starting tone in Reply for me. You can change it for each reply.")
    st.caption("The tone selector also remains available for each individual reply.")
    st.markdown("### 🎨 Appearance & notifications")
    st.caption("Appearance and notification preferences are not configurable yet.")
    st.markdown("### 🛡️ Privacy, security & permissions")
    st.caption("Your signed-in account scopes its conversations and memory. Sensitive actions continue to use the existing per-account permission manager.")
    st.markdown("### 🧠 Memory")
    memories = store.list_memories()
    _mem_q = st.text_input("🔎 Search memories", key="mem_search")
    if _mem_q:
        memories = [m for m in memories if _mem_q.lower() in m.text.lower()]
    if not memories:
        st.info("No memories yet. In AI chat, say: remember that …")
    for memory in memories:
        st.write(f"**#{memory.id}** [{memory.status}] {memory.text}")
    query = st.text_input("Forget memories matching")
    if st.button("Forget matching") and query:
        forgotten = _sensitive("memory.delete", lambda: assistant.forget(query), resource=query) or []
        st.success(f"Forgotten {len(forgotten)} matching memories.")
        st.rerun()

    st.markdown("### 🔗 Connect social media")
    st.caption("Social account connections are coming soon. No social platform is currently connected to this account.")
    _socials=[("📸 Instagram","instagram"),("👍 Facebook","facebook"),("💬 WhatsApp","whatsapp"),("✈️ Telegram","telegram"),("🎵 TikTok","tiktok"),("𝕏 X","x")]
    _scols=st.columns(2)
    for _i,(_label,_key) in enumerate(_socials):
        with _scols[_i%2]:
            st.markdown(f"**{_label}**")
            st.caption("Not connected")
            if st.button(f"Connect {_label.split(' ',1)[1]}", key=f"connect_{_key}", use_container_width=True):
                _sensitive("sensitive.social_connect", lambda: st.info(f"{_label} connection is coming here — you will sign in securely on {_label.split(' ',1)[1]} to finish connecting."), resource=_key)

with backup_tab:
    st.markdown("### 🗄️ Database & Storage")
    import os as _os2
    if _os2.environ.get("SUPABASE_URL"):
        st.success("Persistent database connected (Supabase)")
    else:
        st.info("Add SUPABASE_URL and SUPABASE_ANON_KEY in Streamlit Secrets. Run supabase-schema.sql in Supabase SQL editor.")
    st.metric("Storage usage", "Free plan: 500 MB database")
    st.markdown("### 👑 Admin")
    import os as _os3
    if not st.session_state.get("admin_ok"):
        _ap=st.text_input("Admin password",type="password",key="admin_pw")
        if st.button("Admin sign-in"):
            import hashlib as _hl3
            if (_os3.environ.get("ADMIN_PASSWORD_HASH") and _hl3.sha256(_ap.encode()).hexdigest()==_os3.environ.get("ADMIN_PASSWORD_HASH")) or (_os3.environ.get("ADMIN_PASSWORD") and _ap==_os3.environ.get("ADMIN_PASSWORD")):
                st.session_state.admin_ok=True; st.rerun()
            else: st.error("Wrong admin password or ADMIN_PASSWORD not set in Secrets.")
    else:
        st.markdown('<div style="background:#7f1d1d;color:white;padding:20px;border-radius:18px"><h2>👑 ADMIN DASHBOARD</h2><p>Users · Create user · View as customer · Storage/usage · Provider/model · Controls</p></div>',unsafe_allow_html=True)
        st.dataframe([{"email":"muskbillboard@gmail.com","role":"admin","status":"active"}])
        _cu_email=st.text_input("Create user email")
        if st.button("Create user"):
            _sensitive("admin.create_user", lambda: st.info("Manage users in Supabase Auth dashboard until service key is connected server-side."), resource=_cu_email or None)
        st.caption("Change admin password: update ADMIN_PASSWORD_HASH in Streamlit Secrets.")
        st.write("**Users** — manage in Supabase Auth dashboard; disable/delete/roles there until service key connected.")
        if st.button("👁️ View as customer"):
            if _sensitive("admin.view_as_customer", lambda: True):
                st.session_state.view_as_customer=True; st.rerun()
        if st.session_state.get("view_as_customer"):
            st.info("Customer preview: AI + Voice only, no admin/provider.")
            if st.button("Exit customer preview"):
                st.session_state.view_as_customer=False; st.rerun()
    st.caption(f"Provider: {assistant.provider.name} · Model: {assistant.config.model}") if st.session_state.get("admin_ok") else st.caption("")
    st.markdown("### 👤 Account")
    st.caption("Profile, credentials/account, backup, export and import live here.")
    st.markdown("### 🛡️ Backup")
    if assistant.config.store_backend == "supabase":
        st.caption("This creates a private JSON export for your account. Database-level snapshots are managed in Supabase.")
    _backup_label = "Create account export" if assistant.config.store_backend == "supabase" else "Back up database"
    if st.button(_backup_label):
        _bp=_sensitive("account.backup", lambda: store.backup_db('data/backups'))
        if _bp: st.success(f"Backup written: {_bp}")
    _export=_sensitive("account.export", lambda: json.dumps(store.export_dict(), indent=2))
    if _export is not None:
        st.download_button(
        "Download JSON export",
        data=_export,
        file_name="personal_ai_export.json",
        mime="application/json",
        )
