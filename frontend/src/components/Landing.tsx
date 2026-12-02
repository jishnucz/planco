import { useEffect, useRef, useState } from "react";
import { api, setToken, type Design } from "../api";
import { useLang } from "../i18n";
import { BeforeAfter } from "./BeforeAfter";
import { FeedbackDialog } from "./Feedback";
import { Gallery, TITLE_ML } from "./Gallery";
import { PlanThumbnail } from "./PlanDrawing";

// the landing and sign-in pages' own words, English and Malayalam
const W = {
  navWhy: ["Why PlanCo", "എന്തുകൊണ്ട്"], navHow: ["How it works", "എങ്ങനെ"], navFeatures: ["Features", "സൗകര്യങ്ങൾ"], navTemplates: ["Designs", "ഡിസൈനുകൾ"], navFaq: ["FAQ", "ചോദ്യങ്ങൾ"],
  seeTitle: ["From a hand sketch to a house you can see", "കൈകൊണ്ട് വരച്ച സ്കെച്ചിൽ നിന്ന് കാണാൻ കഴിയുന്ന വീട് വരെ"],
  seeSub: ["24 seconds: a plain sketch becomes a checked plan, a house in 3D and a sheet to share.", "24 സെക്കൻഡിൽ: ഒരു സാധാരണ സ്കെച്ച് പരിശോധിച്ച പ്ലാനും 3D വീടും പങ്കുവെക്കാവുന്ന ഷീറ്റുമാകുന്നു."],
  seeAlt: ["Demo video, no sound: a hand sketch of a 2-bedroom house, the plan PlanCo draws from it, its checks, the house in 3D by day and evening, and the sheet to share.",
    "ഡെമോ വീഡിയോ, ശബ്ദമില്ല: 2 കിടപ്പുമുറി വീടിന്റെ കൈകൊണ്ട് വരച്ച സ്കെച്ച്, അതിൽ നിന്ന് PlanCo വരയ്ക്കുന്ന പ്ലാൻ, അതിന്റെ പരിശോധനകൾ, പകലും സന്ധ്യയ്ക്കുമുള്ള 3D വീട്, പങ്കുവെക്കാനുള്ള ഷീറ്റ്."],
  heroTitle: ["Your house plan, checked before it goes for approval.", "നിങ്ങളുടെ വീടിന്റെ പ്ലാൻ, അംഗീകാരത്തിന് പോകും മുമ്പേ പരിശോധിച്ച്."],
  heroText: ["Type your plot size or photograph a hand sketch. PlanCo draws the plan, checks it against the building rules, shows it in 3D, and prepares the 1:100 drawings, the estimate and the permit papers for your engineer to sign.", "പ്ലോട്ടിന്റെ അളവ് ടൈപ്പ് ചെയ്യുക, അല്ലെങ്കിൽ കൈകൊണ്ട് വരച്ച സ്കെച്ചിന്റെ ഫോട്ടോ എടുക്കുക. PlanCo പ്ലാൻ വരയ്ക്കുന്നു, കെട്ടിട നിയമങ്ങൾ പ്രകാരം പരിശോധിക്കുന്നു, 3D-ൽ കാണിക്കുന്നു, എഞ്ചിനീയർക്ക് ഒപ്പിടാനുള്ള 1:100 ഡ്രോയിംഗുകളും എസ്റ്റിമേറ്റും പെർമിറ്റ് രേഖകളും തയ്യാറാക്കുന്നു."],
  freeAccount: ["Create a free account", "സൗജന്യ അക്കൗണ്ട് ഉണ്ടാക്കുക"],
  fact1: ["Free to use", "സൗജന്യം"], fact2: ["Building rule checks", "കെട്ടിട നിയമ പരിശോധന"], fact3: ["Vastu guidance", "വാസ്തു നിർദ്ദേശങ്ങൾ"], fact4: ["English and മലയാളം", "English, മലയാളം"],
  whyTitle: ["Three usual ways to get a house plan, and PlanCo", "വീടിന്റെ പ്ലാൻ കിട്ടാനുള്ള മൂന്ന് സാധാരണ വഴികളും PlanCo-യും"],
  whySub: ["PlanCo does not replace your engineer. It gets you to a checked draft first, so their visit is about signing, not starting.", "PlanCo എഞ്ചിനീയർക്ക് പകരമല്ല. പരിശോധിച്ച ഒരു കരട് ആദ്യമേ തയ്യാറാക്കുന്നു; എഞ്ചിനീയറുടെ ജോലി തുടങ്ങലല്ല, ഒപ്പിടലാകും."],
  colDraft: ["A draftsman or designer", "ഡ്രാഫ്റ്റ്സ്മാൻ / ഡിസൈനർ"], colReady: ["A ready-made plan online", "ഓൺലൈനിലെ റെഡിമെയ്ഡ് പ്ലാൻ"], colApp: ["A home design app", "ഹോം ഡിസൈൻ ആപ്പ്"],
  rowCost: ["What it costs", "ചെലവ്"], rowTime: ["How long it takes", "എടുക്കുന്ന സമയം"], rowPlot: ["Made for your plot", "നിങ്ങളുടെ പ്ലോട്ടിന്"],
  rowRules: ["Checked for your setbacks and rules", "സെറ്റ്ബാക്കും നിയമങ്ങളും പരിശോധിച്ച്"], rowSet: ["A permit drawing set", "പെർമിറ്റ് ഡ്രോയിംഗ്"], rowChange: ["Changing it", "മാറ്റം വരുത്താൻ"],
  draftCost: ["₹2.50 to ₹10 a sq ft, more for 3D", "ചതുരശ്ര അടിക്ക് ₹2.50 മുതൽ ₹10 വരെ, 3D-ക്ക് കൂടുതൽ"], readyCost: ["₹1,500 to ₹14,000 a plan", "ഒരു പ്ലാനിന് ₹1,500 മുതൽ ₹14,000 വരെ"],
  appCost: ["Free to start; exports often paid", "തുടക്കം സൗജന്യം; എക്സ്പോർട്ടിന് പലപ്പോഴും പണം"], usCost: ["Free", "സൗജന്യം"],
  draftTime: ["Days to weeks", "ദിവസങ്ങൾ മുതൽ ആഴ്ചകൾ"], readyTime: ["1 to 7 days", "1 മുതൽ 7 ദിവസം"], appTime: ["As long as it takes to learn", "പഠിക്കാനെടുക്കുന്ന സമയം"], usTime: ["Minutes for a first draft", "ആദ്യ കരടിന് മിനിറ്റുകൾ"],
  yes: ["Yes", "ഉണ്ട്"], no: ["No", "ഇല്ല"], readyPlot: ["No: a standard plot size", "ഇല്ല: ഒരു സാധാരണ പ്ലോട്ട് അളവിന്"], appPlot: ["If you draw it", "നിങ്ങൾ വരച്ചാൽ"],
  usPlot: ["Yes, from your sizes or sketch", "ഉണ്ട്, നിങ്ങളുടെ അളവിൽ നിന്നോ സ്കെച്ചിൽ നിന്നോ"], draftRules: ["Depends on the person", "ആളെ ആശ്രയിച്ച്"],
  readyRules: ["No: not made for your plot", "ഇല്ല: നിങ്ങളുടെ പ്ലോട്ടിനായി ഉണ്ടാക്കിയതല്ല"], usRules: ["Yes, each check names its rule", "ഉണ്ട്, ഓരോ പരിശോധനയും അതിന്റെ നിയമം കാണിക്കുന്നു"],
  readySet: ["Sometimes, at extra cost", "ചിലപ്പോൾ, അധിക ചെലവിൽ"], usSet: ["A draft for your engineer to sign", "എഞ്ചിനീയർക്ക് ഒപ്പിടാനുള്ള കരട്"],
  draftChange: ["Ask and wait", "ചോദിച്ച് കാത്തിരിക്കണം"], readyChange: ["Not offered", "സാധ്യമല്ല"], appChange: ["Yes, by drawing", "ഉണ്ട്, വരച്ച്"], usChange: ["Yes, by tapping or typing", "ഉണ്ട്, തൊട്ടോ ടൈപ്പ് ചെയ്തോ"],
  whyNote: ["Typical prices from public listings of Indian designers and plan sellers, November 2026. They vary by place and scope.", "ഇന്ത്യയിലെ ഡിസൈനർമാരുടെയും പ്ലാൻ വിൽപ്പനക്കാരുടെയും പൊതു ലിസ്റ്റിംഗുകളിലെ സാധാരണ നിരക്കുകൾ, നവംബർ 2026. സ്ഥലവും ജോലിയും അനുസരിച്ച് മാറും."],
  fName: ["Name", "പേര്"], fEmail: ["Email", "ഇമെയിൽ"], fPassword: ["Password", "പാസ്‌വേഡ്"], fMin8: [" (at least 8 characters)", " (കുറഞ്ഞത് 8 അക്ഷരങ്ങൾ)"],
  privacy: ["Privacy", "സ്വകാര്യത"], terms: ["Terms of use", "ഉപയോഗ നിബന്ധനകൾ"], source: ["Source code (AGPL-3.0)", "സോഴ്സ് കോഡ് (AGPL-3.0)"],
  flowTitle: ["From a sketch to a drawing set", "സ്കെച്ചിൽ നിന്ന് ഡ്രോയിംഗിലേക്ക്"],
  flow1: ["1. Your sketch or measurements", "1. നിങ്ങളുടെ സ്കെച്ച് അല്ലെങ്കിൽ അളവുകൾ"],
  flow1t: ["Photograph a paper sketch, upload a PDF or DXF, or type the plot size. The AI reads the sizes; you check every value.", "പേപ്പർ സ്കെച്ചിന്റെ ഫോട്ടോ എടുക്കുക, PDF / DXF അപ്‌ലോഡ് ചെയ്യുക, അല്ലെങ്കിൽ പ്ലോട്ടിന്റെ അളവ് ടൈപ്പ് ചെയ്യുക. AI അളവുകൾ വായിക്കുന്നു; ഓരോ മൂല്യവും നിങ്ങൾ പരിശോധിക്കുന്നു."],
  flow2: ["2. An editable plan", "2. മാറ്റാവുന്ന പ്ലാൻ"],
  flow2t: ["Walls, doors, windows and dimensions you can change. Rooms are drawn where your drawing shows them; nothing is added without asking.", "ചുവരുകൾ, വാതിലുകൾ, ജനലുകൾ, അളവുകൾ: എല്ലാം മാറ്റാം. നിങ്ങളുടെ ഡ്രോയിംഗിൽ ഉള്ളിടത്ത് മുറികൾ വരയ്ക്കുന്നു; ചോദിക്കാതെ ഒന്നും ചേർക്കില്ല."],
  flow3: ["3. The same house in 3D", "3. അതേ വീട് 3D-ൽ"],
  flow3t: ["Walk inside, climb the stairs, take the roof off, see it at dusk. Then download a 1:100 PDF, DXF for AutoCAD and IFC.", "അകത്ത് നടക്കുക, കോണി കയറുക, മേൽക്കൂര മാറ്റുക, സന്ധ്യയിൽ കാണുക. പിന്നെ 1:100 PDF, AutoCAD-നുള്ള DXF, IFC എന്നിവ ഡൗൺലോഡ് ചെയ്യുക."],
  whoTitle: ["Who it is for", "ആർക്കുവേണ്ടി"],
  who1: ["House owners", "വീട്ടുടമകൾ"],
  who1t: ["See your house before you build: a plan, a 3D model you can walk through, and plain-language checks (a room without a window, a terrace without a door).", "പണിയുന്നതിന് മുമ്പ് വീട് കാണുക: പ്ലാൻ, അകത്ത് നടക്കാവുന്ന 3D മോഡൽ, ലളിതമായ പരിശോധനകൾ (ജനലില്ലാത്ത മുറി, വാതിലില്ലാത്ത ടെറസ്)."],
  who2: ["Draftsmen and engineers", "ഡ്രാഫ്റ്റ്സ്മാൻമാരും എഞ്ചിനീയർമാരും"],
  who2t: ["A first draft in minutes from a brief or a sketch, with a permit-style sheet at 1:100, DXF and IFC. Rule checks show which values were checked against the official text.", "ആവശ്യങ്ങളുടെ പട്ടികയിൽ നിന്നോ സ്കെച്ചിൽ നിന്നോ മിനിറ്റുകൾക്കകം ആദ്യ കരട്: 1:100 പെർമിറ്റ് ഷീറ്റ്, DXF, IFC. ഏതെല്ലാം മൂല്യങ്ങൾ ഔദ്യോഗിക നിയമപാഠവുമായി ഒത്തുനോക്കിയെന്ന് കേരള നിയമ പരിശോധന കാണിക്കുന്നു."],
  who3: ["Contractors and supervisors", "കോൺട്രാക്ടർമാരും സൂപ്പർവൈസർമാരും"],
  who3t: ["The estimate and fees for the Panchayat, the K-SMART steps after the permit, site calculations, and a site problem log with photos.", "പഞ്ചായത്തിനുള്ള എസ്റ്റിമേറ്റും ഫീസുകളും, പെർമിറ്റിന് ശേഷമുള്ള K-SMART ഘട്ടങ്ങൾ, സൈറ്റ് കണക്കുകൂട്ടലുകൾ, ഫോട്ടോകളോടെ സൈറ്റ് പ്രശ്ന രേഖ."],
  faqTitle: ["Questions", "ചോദ്യങ്ങൾ"],
  featTitle: ["Everything a house permit needs, in one place", "ഒരു വീടിന്റെ പെർമിറ്റിന് വേണ്ടതെല്ലാം, ഒരിടത്ത്"],
  featSub: ["Built for contractors, supervisors, engineers and the families they build for.", "കേരളത്തിലെ കോൺട്രാക്ടർമാർക്കും സൂപ്പർവൈസർമാർക്കും എഞ്ചിനീയർമാർക്കും അവർ വീട് പണിയുന്ന കുടുംബങ്ങൾക്കും."],
  f1: ["From a sketch or a few sizes", "സ്കെച്ചിൽ നിന്നോ കുറച്ച് അളവുകളിൽ നിന്നോ"], f1t: ["Photograph a hand sketch, upload a PDF or DXF, or type the plot size. You check every value before it is used.", "കൈകൊണ്ട് വരച്ച സ്കെച്ചിന്റെ ഫോട്ടോ, PDF, DXF, അല്ലെങ്കിൽ പ്ലോട്ടിന്റെ അളവ്. ഓരോ മൂല്യവും നിങ്ങൾ പരിശോധിക്കുന്നു."],
  f2: ["Building rules, checked", "കെട്ടിട നിയമങ്ങൾ, പരിശോധിച്ച്"], f2t: ["Setbacks, coverage, FAR, room sizes, stairs, doors and ventilation, in plain words. Today the checks follow Kerala's KPBR / KMBR 2019.", "സെറ്റ്ബാക്ക്, കവറേജ്, FAR, മുറിയുടെ വലിപ്പം, കോണി, വാതിൽ, വായുസഞ്ചാരം: KPBR / KMBR 2019 അനുസരിച്ച്, ലളിതമായ വാക്കുകളിൽ."],
  f3: ["The permit drawing set", "പെർമിറ്റിനുള്ള ഡ്രോയിംഗ്"], f3t: ["Plan, elevation, section and site plan at 1:100 with the title block, as PDF, AutoCAD DXF and SVG.", "പ്ലാൻ, എലിവേഷൻ, സെക്ഷൻ, സൈറ്റ് പ്ലാൻ 1:100-ൽ, ടൈറ്റിൽ ബ്ലോക്കോടെ: PDF, AutoCAD DXF, SVG."],
  f4: ["See it in 3D, day or dusk", "3D-ൽ കാണുക, പകലോ സന്ധ്യയോ"], f4t: ["Walk inside, take the roof off, and make pictures of every side for the owner, the family or the bank.", "അകത്ത് നടക്കുക, മേൽക്കൂര മാറ്റുക, ഉടമയ്ക്കും കുടുംബത്തിനും ബാങ്കിനും എല്ലാ വശത്തുനിന്നുമുള്ള ചിത്രങ്ങൾ."],
  f5: ["Estimate, fees and after the permit", "എസ്റ്റിമേറ്റ്, ഫീസ്, പെർമിറ്റിന് ശേഷം"], f5t: ["The construction cost the K-SMART form asks for, the permit fees and labour cess, then the plinth and completion steps and the property tax.", "K-SMART ഫോമിൽ ചോദിക്കുന്ന നിർമ്മാണ ചെലവ്, പെർമിറ്റ് ഫീസ്, തൊഴിലാളി സെസ്; പിന്നെ പ്ലിന്ത്, പൂർത്തീകരണ ഘട്ടങ്ങൾ, കെട്ടിട നികുതി."],
  f6: ["Vastu, if your family asks", "വാസ്തു, കുടുംബം ചോദിച്ചാൽ"], f6t: ["See where the kitchen, bedrooms, toilets, prayer room, stairs and main door sit against common Vastu guidance. Nothing moves unless you move it.", "അടുക്കള, കിടപ്പുമുറികൾ, ടോയ്‌ലറ്റ്, പ്രാർത്ഥനാ മുറി, കോണി, പ്രധാന വാതിൽ എന്നിവ സാധാരണ വാസ്തു നിർദ്ദേശപ്രകാരം എവിടെയെന്ന് കാണുക. നിങ്ങൾ മാറ്റാതെ ഒന്നും മാറില്ല."],
  ctaTitle: ["Start your next project with PlanCo.", "അടുത്ത പ്രോജക്റ്റ് PlanCo-യിൽ തുടങ്ങൂ."],
  ctaText: ["Start from your plot size or a sketch. A free account is all you need.", "പ്ലോട്ടിന്റെ അളവിൽ നിന്നോ സ്കെച്ചിൽ നിന്നോ തുടങ്ങുക. ഒരു സൗജന്യ അക്കൗണ്ട് മതി."],
  welcome: ["Welcome back", "വീണ്ടും സ്വാഗതം"], welcomeSub: ["Sign in to open your house plans.", "നിങ്ങളുടെ പ്ലാനുകൾ തുറക്കാൻ ലോഗിൻ ചെയ്യുക."],
  join: ["Create your account", "അക്കൗണ്ട് ഉണ്ടാക്കുക"], joinSub: ["Free. Your plans stay on this server, under your account.", "സൗജന്യം. നിങ്ങളുടെ പ്ലാനുകൾ ഈ സെർവറിൽ, നിങ്ങളുടെ അക്കൗണ്ടിൽ."],
  forgot: ["Forgot password?", "പാസ്‌വേഡ് മറന്നോ?"],
  noAccount: ["New here?", "പുതിയ ആളാണോ?"], haveAccount: ["Already have an account?", "അക്കൗണ്ട് ഉണ്ടോ?"], or: ["or", "അല്ലെങ്കിൽ"],
  backHome: ["Back to the home page", "ഹോം പേജിലേക്ക്"],
  sideTitle: ["One workspace, from site measurements to permit.", "സൈറ്റ് അളവു മുതൽ പെർമിറ്റ് വരെ, ഒരേ ഇടത്ത്."],
  side1: ["A drawing set at 1:100 the engineer can sign", "എഞ്ചിനീയർക്ക് ഒപ്പിടാവുന്ന 1:100 ഡ്രോയിംഗ്"], side2: ["Building rule checks in plain words", "ലളിതമായ ഭാഷയിൽ കേരള നിയമ പരിശോധന"],
  side3: ["3D, pictures, estimate and K-SMART papers", "3D, ചിത്രങ്ങൾ, എസ്റ്റിമേറ്റ്, K-SMART രേഖകൾ"],
  footerNote: ["Drafts for house permits. Drawings must be checked and signed by a registered engineer or licensee.", "കേരള വീട് പെർമിറ്റിനുള്ള കരട്. രജിസ്റ്റേർഡ് എഞ്ചിനീയറോ ലൈസൻസിയോ പരിശോധിച്ച് ഒപ്പിടണം."],
} as const;
type WKey = keyof typeof W;

export function LangSwitch() {
  const [lang, setLang] = useLang();
  return (
    <div className="seg" role="group" aria-label="Language">
      <button aria-pressed={lang === "en"} onClick={() => setLang("en")}>English</button>
      <button aria-pressed={lang === "ml"} onClick={() => setLang("ml")}>മലയാളം</button>
    </div>
  );
}

/** Signed out: a Settings button with the language inside it (signed in, the account menu holds the same choice). */
export function GuestSettings() {
  const [lang, setLang, t] = useLang();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    box.current?.querySelector<HTMLElement>("[role=menuitemradio][aria-checked=true]")?.focus();
    const away = (e: PointerEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") { setOpen(false); box.current?.querySelector<HTMLElement>("button")?.focus(); } };
    document.addEventListener("pointerdown", away);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("pointerdown", away); document.removeEventListener("keydown", esc); };
  }, [open]);
  return (
    <div className="account guest-settings" ref={box}>
      <button className="btn guest-settings-btn" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)}>
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden>
          <circle cx="12" cy="12" r="3" /><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" />
        </svg>
        <span>{t("settings")}</span>
      </button>
      {open && (
        <div className="menu account-menu" role="menu" aria-label={t("settings")}>
          <div className="account-lang" role="group" aria-label={t("language")}>
            <span className="tiny muted">{t("language")}</span>
            {([["en", "English"], ["ml", "മലയാളം"]] as const).map(([l, label]) => (
              <button key={l} role="menuitemradio" aria-checked={lang === l} className="list-item" onClick={() => { setLang(l); setOpen(false); }}>{label}</button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

/** The 24-second demo (made from the app's own screens): plays muted while on screen; not by itself for people who
 *  asked their device for less motion; the controls pause it. */
function DemoVideo({ label }: { label: string }) {
  const ref = useRef<HTMLVideoElement>(null);
  useEffect(() => {
    const v = ref.current;
    if (!v || window.matchMedia?.("(prefers-reduced-motion: reduce)").matches || typeof IntersectionObserver === "undefined") return;
    const io = new IntersectionObserver(([e]) => { if (e.isIntersecting) v.play().catch(() => undefined); else v.pause(); }, { threshold: 0.4 });
    io.observe(v);
    return () => io.disconnect();
  }, []);
  return <video ref={ref} className="land-video" src="/media/planco-demo.webm" poster="/media/planco-demo-poster.jpg" muted loop playsInline controls
    preload="metadata" width={1280} height={720} aria-label={label} data-testid="demo-video" />;
}

function useWords() {
  const [lang, , t] = useLang();
  return { t, lang, w: (k: WKey) => W[k][lang === "ml" ? 1 : 0] };
}

const go = (hash: string) => { window.location.hash = hash; };

// line icons for the feature grid, one stroke weight, drawn in the text colour
const ICON: Record<string, JSX.Element> = {
  f1: <path d="M4 20l4-1 11-11-3-3L5 16l-1 4zM14 6l3 3" />,
  f2: <><path d="M12 3l7 3v5c0 5-3.5 8-7 10-3.5-2-7-5-7-10V6l7-3z" /><path d="M9 12l2 2 4-4" /></>,
  f3: <><path d="M4 4h16v16H4z" /><path d="M4 9h16M9 9v11" /></>,
  f4: <><path d="M12 3l8 4.5v9L12 21l-8-4.5v-9L12 3z" /><path d="M12 12l8-4.5M12 12v9M12 12L4 7.5" /></>,
  f5: <><path d="M7 4h10M7 9h10M10 4c4 0 5 5 0 5H7l8 11" /></>,
  f6: <><circle cx="12" cy="12" r="9" /><path d="M12 5l2.6 7H9.4L12 5z" /><path d="M12 16v3" /></>,
};

// the comparison: one row per question, the usual three ways and PlanCo (last column)
const WHY: [WKey, WKey, WKey, WKey, WKey][] = [
  ["rowCost", "draftCost", "readyCost", "appCost", "usCost"],
  ["rowTime", "draftTime", "readyTime", "appTime", "usTime"],
  ["rowPlot", "yes", "readyPlot", "appPlot", "usPlot"],
  ["rowRules", "draftRules", "readyRules", "no", "usRules"],
  ["rowSet", "yes", "readySet", "no", "usSet"],
  ["rowChange", "draftChange", "readyChange", "appChange", "usChange"],
];
// the questions on the home page: [[question, answer] in English, the same in Malayalam]
const FAQ: [[string, string], [string, string]][] = [
  [["Is it really free?", "Yes. PlanCo runs on your own computer or your office's server. Reading photos of sketches uses an AI service with its own free allowance; when that runs out, you can still type the sizes."],
   ["ഇത് ശരിക്കും സൗജന്യമാണോ?", "അതെ. PlanCo നിങ്ങളുടെ സ്വന്തം കമ്പ്യൂട്ടറിലോ ഓഫീസ് സെർവറിലോ പ്രവർത്തിക്കുന്നു. സ്കെച്ചുകളുടെ ഫോട്ടോ വായിക്കാൻ സ്വന്തം സൗജന്യ പരിധിയുള്ള ഒരു AI സേവനം ഉപയോഗിക്കുന്നു; അത് തീർന്നാലും അളവുകൾ ടൈപ്പ് ചെയ്യാം."]],
  [["Does it follow Vastu?", "It shows where the kitchen, bedrooms, toilets, prayer room, stairs and main door sit against common Vastu guidance, so you can discuss it with your Sthapathi. It never moves rooms for Vastu by itself, and Kerala's Thachu Shastra can differ."],
   ["വാസ്തു നോക്കുമോ?", "അടുക്കള, കിടപ്പുമുറികൾ, ടോയ്‌ലറ്റ്, പ്രാർത്ഥനാ മുറി, കോണി, പ്രധാന വാതിൽ എന്നിവ സാധാരണ വാസ്തു നിർദ്ദേശപ്രകാരം എവിടെയെന്ന് കാണിക്കുന്നു; അത് സ്ഥപതിയുമായി ചർച്ച ചെയ്യാം. വാസ്തുവിനായി ആപ്പ് സ്വയം മുറികൾ മാറ്റില്ല; കേരളത്തിലെ തച്ചുശാസ്ത്രം വ്യത്യസ്തമാകാം."]],
  [["Is the drawing approved or ready to submit?", "No. It is a draft. A registered engineer or licensee must check it, sign it and submit it on K-SMART. The rule checks are a help, not an approval."],
   ["ഡ്രോയിംഗ് അംഗീകരിച്ചതാണോ, സമർപ്പിക്കാൻ തയ്യാറാണോ?", "അല്ല. ഇത് ഒരു കരടാണ്. രജിസ്റ്റേർഡ് എഞ്ചിനീയറോ ലൈസൻസിയോ പരിശോധിച്ച് ഒപ്പിട്ട് K-SMART-ൽ സമർപ്പിക്കണം. നിയമ പരിശോധനകൾ ഒരു സഹായമാണ്, അംഗീകാരമല്ല."]],
  [["Will the app change my plan?", "Not on its own. When a check finds a problem it suggests a fix; nothing changes until you press Apply, and Undo always works. The drawing you uploaded is kept unchanged."],
   ["ആപ്പ് എന്റെ പ്ലാൻ മാറ്റുമോ?", "സ്വയം മാറ്റില്ല. ഒരു പ്രശ്നം കണ്ടാൽ പരിഹാരം നിർദ്ദേശിക്കും; Apply അമർത്തുന്നതുവരെ ഒന്നും മാറില്ല, പഴയപടി എപ്പോഴും സാധ്യമാണ്. നിങ്ങൾ അപ്‌ലോഡ് ചെയ്ത ഡ്രോയിംഗ് മാറ്റമില്ലാതെ സൂക്ഷിക്കുന്നു."]],
  [["Where is my data kept?", "On the server this app runs on, under your account. The Privacy page has the details."],
   ["എന്റെ വിവരങ്ങൾ എവിടെ സൂക്ഷിക്കുന്നു?", "ഈ ആപ്പ് പ്രവർത്തിക്കുന്ന സെർവറിൽ, നിങ്ങളുടെ അക്കൗണ്ടിൽ. ഡെമോ നോക്കൂ അമർത്തുന്ന എല്ലാവരും ഡെമോ അക്കൗണ്ട് പങ്കിടുന്നു; സ്വകാര്യ വിവരങ്ങൾ അവിടെ നൽകരുത്. വിശദാംശങ്ങൾ സ്വകാര്യത പേജിൽ."]],
  [["What does the AI do?", "It reads sketches and understands typed requests. The plan geometry, checks, quantities and exports are worked out by the app's own code, and you approve every change."],
   ["AI എന്ത് ചെയ്യുന്നു?", "സ്കെച്ചുകൾ വായിക്കുകയും ടൈപ്പ് ചെയ്ത ആവശ്യങ്ങൾ മനസ്സിലാക്കുകയും ചെയ്യുന്നു. പ്ലാനിന്റെ ജ്യാമിതി, പരിശോധനകൾ, അളവുകൾ, എക്സ്പോർട്ടുകൾ എന്നിവ ആപ്പിന്റെ സ്വന്തം കോഡ് കണക്കാക്കുന്നു; ഓരോ മാറ്റവും നിങ്ങൾ അംഗീകരിക്കുന്നു."]],
  [["What can I bring, and what do I get?", "Bring typed sizes, a photo of a sketch, a PDF plan or a DXF. Get the drawing sheet PDF (A3 to A1 at 1:100), DXF, SVG, IFC, a 3D model, the plan estimate, K-SMART forms, quantities and a site report."],
   ["എന്ത് കൊണ്ടുവരാം, എന്ത് കിട്ടും?", "ടൈപ്പ് ചെയ്ത അളവുകൾ, സ്കെച്ചിന്റെ ഫോട്ടോ, PDF പ്ലാൻ, അല്ലെങ്കിൽ DXF. കിട്ടുന്നത്: ഡ്രോയിംഗ് ഷീറ്റ് PDF (A3 മുതൽ A1 വരെ, 1:100), DXF, SVG, IFC, 3D മോഡൽ, എസ്റ്റിമേറ്റ്, K-SMART ഫോമുകൾ, അളവുപട്ടിക, സൈറ്റ് റിപ്പോർട്ട്."]],
  [["What does it not do yet?", "Structural design, three-storey layouts, reading doors and windows from drawings, and K-SMART submission. Photos of printed plans are read less reliably than clear sketches."],
   ["ഇപ്പോൾ ചെയ്യാത്തത് എന്തെല്ലാം?", "സ്ട്രക്ചറൽ ഡിസൈൻ, മൂന്ന് നില ലേഔട്ടുകൾ, ഡ്രോയിംഗിൽ നിന്ന് വാതിലും ജനലും വായിക്കൽ, K-SMART സമർപ്പണം. അച്ചടിച്ച പ്ലാനുകളുടെ ഫോട്ടോകൾ വ്യക്തമായ സ്കെച്ചുകളേക്കാൾ കുറഞ്ഞ കൃത്യതയോടെയാണ് വായിക്കുന്നത്."]],
];
const scrollTo = (id: string) => (e: React.MouseEvent) => { e.preventDefault(); document.getElementById(id)?.scrollIntoView({ behavior: "smooth" }); };

/** The public home page: what the app does, for a first-time visitor. */
export function Landing() {
  const { t, w, lang } = useWords();
  const [contact, setContact] = useState(false);
  return (
    <div className="brand land">
      <header className="land-nav">
        <div className="land-nav-in">
          <a className="land-logo" href="#/" aria-label={t("appName")}><span className="brand-badge" aria-hidden>P</span><span className="land-logo-text">{t("appName")}</span></a>
          <nav className="land-links" aria-label="Sections">
            <a href="#why" onClick={scrollTo("why")}>{w("navWhy")}</a>
            <a href="#how" onClick={scrollTo("how")}>{w("navHow")}</a>
            <a href="#features" onClick={scrollTo("features")}>{w("navFeatures")}</a>
            <a href="#templates" onClick={scrollTo("templates")}>{w("navTemplates")}</a>
            <a href="#faq" onClick={scrollTo("faq")}>{w("navFaq")}</a>
          </nav>
          <div className="land-auth">
            <GuestSettings />
            <button className="btn land-signin" onClick={() => go("#/login")}>{t("signIn")}</button>
            <button className="btn land-join" onClick={() => go("#/register")}>{t("createAccount")}</button>
          </div>
        </div>
      </header>

      <section className="land-hero">
        <div className="land-hero-in">
          <div>
          <h1 className="land-title">{w("heroTitle")}</h1>
          <p className="land-lead">{w("heroText")}</p>
          <div className="land-ctas">
            <button className="btn land-cta-amber" onClick={() => go("#/register")}>{w("freeAccount")}</button>
            <button className="btn land-cta-ghost" onClick={() => go("#/login")}>{t("signIn")}</button>
          </div>
          <ul className="land-facts">
            {(["fact1", "fact2", "fact3", "fact4"] as const).map((k) => <li key={k}>{w(k)}</li>)}
          </ul>
          </div>
          <figure className="land-hero-pic"><img src="/home/hero.jpg" alt="A contemporary two-storey house with its lights on at dusk" /></figure>
        </div>
      </section>

      <section className="land-sec" id="see" aria-labelledby="see-h">
        <div className="sec-head"><h2 id="see-h" className="brand-h2">{w("seeTitle")}</h2><p className="brand-sub">{w("seeSub")}</p></div>
        <DemoVideo label={w("seeAlt")} />
      </section>

      <section className="land-sec" id="why" aria-labelledby="why-h">
        <div className="sec-head"><h2 id="why-h" className="brand-h2">{w("whyTitle")}</h2><p className="brand-sub">{w("whySub")}</p></div>
        <table className="why-table">
          <thead><tr><td />{(["colDraft", "colReady", "colApp"] as const).map((k) => <th key={k} scope="col">{w(k)}</th>)}<th scope="col" className="us">{t("appName")}</th></tr></thead>
          <tbody>
            {WHY.map(([row, ...cells]) => (
              <tr key={row}>
                <th scope="row">{w(row)}</th>
                {cells.map((c, i) => <td key={i} className={i === 3 ? "us" : undefined} data-col={i === 3 ? t("appName") : w((["colDraft", "colReady", "colApp"] as const)[i])}>{w(c)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
        <p className="tiny muted why-note">{w("whyNote")}</p>
      </section>

      <section className="land-sec land-band" id="how" aria-labelledby="flow-h">
        <div className="land-band-in">
          <div className="sec-head">
            <h2 id="flow-h" className="brand-h2">{w("flowTitle")}</h2>
            <p className="brand-sub">{t("baTitle")}</p>
          </div>
          <div className="duo">
            <figure className="duo-cell">
              <BeforeAfter before="/compare-sketch.jpg" after="/compare-plan.jpg" beforeLabel={t("baSketch")} afterLabel={t("baPlan")} label={t("baTitle")} />
              <figcaption className="small muted">{t("baNote")}</figcaption>
            </figure>
            <div className="duo-cell"><HeroSheet /></div>
          </div>
          <ol className="flow">
            <li><figure><img src="/preview-sketch.jpg" alt="A photo of a hand-drawn house sketch with room sizes in feet" loading="lazy" /></figure>
              <strong>{w("flow1")}</strong><span>{w("flow1t")}</span></li>
            <li><figure><img src="/preview-plan.jpg" alt="A floor plan drawn by the app with walls, doors, windows and dimensions" loading="lazy" /></figure>
              <strong>{w("flow2")}</strong><span>{w("flow2t")}</span></li>
            <li><figure><img src="/home/render-3d.jpg" alt="A modern two-storey house with a car porch, drawn in 3D by the app from one of its designs" loading="lazy" /></figure>
              <strong>{w("flow3")}</strong><span>{w("flow3t")}</span></li>
          </ol>
        </div>
      </section>

      <section className="land-sec" id="features" aria-labelledby="features-h">
        <div className="sec-head"><h2 id="features-h" className="brand-h2">{w("featTitle")}</h2><p className="brand-sub">{w("featSub")}</p></div>
        <div className="land-features">
          {(["f1", "f2", "f3", "f4", "f5", "f6"] as const).map((k) => (
            <article key={k} className="land-feature">
              <span className="land-icon" aria-hidden><svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">{ICON[k]}</svg></span>
              <h3>{w(k)}</h3>
              <p>{w(`${k}t` as WKey)}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="land-sec" id="templates" aria-labelledby="designs-h">
        <div className="sec-head"><h2 id="designs-h" className="brand-h2">{t("designsTitle")}</h2><p className="brand-sub">{t("designsHelp")}</p></div>
        <Gallery busy={false} onUse={() => go("#/register")} actionLabel={t("useDesign")} />
      </section>

      <section className="land-sec" aria-labelledby="who-h">
        <div className="sec-head"><h2 id="who-h" className="brand-h2">{w("whoTitle")}</h2></div>
        <div className="who">
          {(["who1", "who2", "who3"] as const).map((k) => <div key={k} className="card col"><strong>{w(k)}</strong><span>{w(`${k}t` as WKey)}</span></div>)}
        </div>
      </section>

      <section className="land-sec faq" id="faq" aria-labelledby="faq-h">
        <div className="sec-head"><h2 id="faq-h" className="brand-h2">{w("faqTitle")}</h2></div>
        <div className="faq-grid">
          {FAQ.map((f) => { const [q, a] = f[lang === "ml" ? 1 : 0]; return <details key={f[0][0]}><summary>{q}</summary><p>{a}</p></details>; })}
        </div>
      </section>

      <section className="land-cta" aria-labelledby="cta-h">
        <div className="land-cta-in">
          <h2 id="cta-h">{w("ctaTitle")}</h2>
          <p>{w("ctaText")}</p>
          <div className="land-ctas">
            <button className="btn land-cta-amber" onClick={() => go("#/register")}>{w("freeAccount")}</button>
          </div>
        </div>
      </section>

      <footer className="land-foot">
        <div className="land-foot-in">
          <div className="col" style={{ gap: 8 }}>
            <span className="land-logo"><span className="brand-badge" aria-hidden>P</span>{t("appName")}</span>
            <span className="small">{w("footerNote")}</span>
          </div>
          <div className="col small" style={{ gap: 6 }}>
            <a href="#/login">{t("signIn")}</a><a href="#/register">{t("createAccount")}</a>
            <a href="#/privacy">{w("privacy")}</a><a href="#/terms">{w("terms")}</a>
            <a href="https://github.com/jishnucz/planco" target="_blank" rel="noopener noreferrer">{w("source")}</a>
            <button className="link-btn" onClick={() => setContact(true)}>{t("contactUs")}</button>
          </div>
          <span className="tiny land-credits">{t("heroCredit")}</span>
        </div>
      </footer>
      {contact && <FeedbackDialog guest onClose={() => setContact(false)} />}
    </div>
  );
}

/** Sign in and Create account, each a page of its own: a picture and the promise on the left, the form on the right. */
export function AuthPage({ mode, onDone, notice }: { mode: "login" | "register"; onDone: () => void; notice: string }) {
  const { t, w } = useWords();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const login = mode === "login";
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr("");
    try {
      setToken((login ? await api.login(email, password) : await api.register(email, password, name)).token);
      onDone();
    } catch (ex) { setErr((ex as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="brand auth-page">
      <aside className="auth-side">
        <a className="land-logo" href="#/" aria-label={t("appName")}><span className="brand-badge" aria-hidden>P</span><span className="land-logo-text">{t("appName")}</span></a>
        <div className="auth-side-copy">
          <h2>{w("sideTitle")}</h2>
          <ul>{(["side1", "side2", "side3"] as const).map((k) => <li key={k}>{w(k)}</li>)}</ul>
        </div>
      </aside>
      <main className="auth-main">
        <div className="auth-top"><a className="small" href="#/">← {w("backHome")}</a><GuestSettings /></div>
        <form className="auth-card col" onSubmit={submit}>
          <h1>{login ? w("welcome") : w("join")}</h1>
          <p className="muted">{login ? w("welcomeSub") : w("joinSub")}</p>
          {notice && !err && <div className="notice small" role="status">{notice}</div>}
          {!login && <label className="field">{w("fName")}<input className="input" value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" /></label>}
          <label className="field">{w("fEmail")}<input className="input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" /></label>
          <label className="field">{w("fPassword")}{!login && w("fMin8")}
            <input className="input" type="password" required minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} autoComplete={login ? "current-password" : "new-password"} /></label>
          {login && <a className="small auth-forgot" href="#/forgot">{w("forgot")}</a>}
          <button className="btn primary brand-cta" disabled={busy} type="submit">{login ? t("signIn") : t("createAccount")}</button>
          {err && <div className="notice err" role="alert">{err}</div>}
          <p className="small auth-switch">{login ? w("noAccount") : w("haveAccount")}{" "}
            <a href={login ? "#/register" : "#/login"}>{login ? t("createAccount") : t("signIn")}</a></p>
        </form>
      </main>
    </div>
  );
}

/** A real plan made by the app, on a drawing sheet with a title block. */
function HeroSheet() {
  const { t, lang } = useWords();
  const [d, setD] = useState<Design | null>(null);
  useEffect(() => { api.designs(1).then((x) => setD(x[0] ?? null)).catch(() => undefined); }, []);
  return (
    <figure className="hero-sheet" aria-label={t("sampleDrawing")}>
      <div className="hero-sheet-drawing">
        {d ? <PlanThumbnail floor={d.derived.floors[0]} plot={d.derived.plot.boundary} width={560} height={430} />
          : <div className="thinking small"><i /><i /><i /></div>}
      </div>
      <figcaption className="hero-sheet-block">
        <span className="hero-stamp">{t("heroSheetNote")}</span>
        <span><strong>{d ? (lang === "ml" && TITLE_ML[d.id]) || d.title : "…"}</strong></span>
        <span className="muted">{d ? `${d.plot_ft[0]} × ${d.plot_ft[1]} ft, ${d.builtup_sqft} sq ft` : ""}</span>
        <span className="muted">{t("sampleDrawing")}</span>
      </figcaption>
    </figure>
  );
}
