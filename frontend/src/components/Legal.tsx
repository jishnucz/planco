import { useLang } from "../i18n";
import { GuestSettings } from "./Landing";

// Plain-language privacy and terms pages. Every statement describes what the code does (checked against backend/app:
// PBKDF2 password hashes, plan deletion, the AI services and Google Maps); change them together with the code.
type Section = [string, string];
const UPDATED = "25 November 2026";

const PRIVACY: Record<"en" | "ml", { title: string; sections: Section[] }> = {
  en: {
    title: "Privacy",
    sections: [
      ["Who keeps your data", "PlanCo runs on a computer or server set up by you, your office or your contractor. Your plans are kept there, under your account, and whoever runs that server is responsible for them. The shared test copy at planco.onrender.com runs on Render, keeps its database at Neon (both in Singapore) and reaches you through Cloudflare; they hold or pass on the data only to run the service."],
      ["What is kept", "Your name, email and password (the password only as a salted PBKDF2 hash, never as typed); your plans with their versions and undo history; drawings and photos you upload; site problem photos; and a short log of what was changed and when. If you save your own AI key, it is kept encrypted and never shown again."],
      ["What is sent elsewhere", "Nothing, unless you use one of these. Reading a sketch or photo, the typed assistant and lifelike pictures send that picture or text to an AI service: the one set up on the server (for example Google Gemini, Groq, Anthropic Claude or OpenRouter), or the one whose key you saved in Profile and settings, under that service's own privacy terms. On a free key the service may use what it receives to improve its products (Google says so for Gemini's free tier). Without an AI key nothing is sent, and you type the sizes yourself. The location map is Google Maps, so Google receives the place you look up."],
      ["Messages to the PlanCo team", "Send feedback (in the account menu) and Contact us (on the home page) send your message to the people who make PlanCo, with your name and e-mail so they can reply. Messages are kept with your account and deleted with it; a message from Contact us is deleted on request. Do not include passwords or keys."],
      ["No ads, no tracking", "PlanCo has no advertising, no analytics and no tracking cookies. Your browser keeps only your sign-in, your language and a few display choices (Easy or Advanced mode, paper size, AutoCAD version)."],
      ["Sharing a plan", "A plan is shared only when you press Create a share link. Anyone with that link can look at the plan and its 3D view without signing in, but not change it. Names, addresses, the engineer's details, survey and parcel numbers and the map location are left out of what they see. Stop sharing turns the link off at once. People with the link can send you a comment with the name they type; only you see comments, you can delete them, and they are deleted with the plan."],
      ["Your data and deleting it", "Profile and settings has Download my data (everything stored for your account, as one file) and Delete my account, which removes the account with every plan, version, uploaded drawing, photo and share link; it cannot be undone. Deleting one plan from My house plans removes it with its versions, history, chat and files; files a copy of the plan still uses stay with the copy. If you forget your password, Forgot password? on the sign-in page emails you a one-hour link; if this PlanCo has no email service, whoever runs it can reset it for you."],
    ],
  },
  ml: {
    title: "സ്വകാര്യത",
    sections: [
      ["നിങ്ങളുടെ വിവരങ്ങൾ ആര് സൂക്ഷിക്കുന്നു", "നിങ്ങളോ നിങ്ങളുടെ ഓഫീസോ കോൺട്രാക്ടറോ സജ്ജമാക്കിയ കമ്പ്യൂട്ടറിലോ സെർവറിലോ ആണ് PlanCo പ്രവർത്തിക്കുന്നത്. നിങ്ങളുടെ പ്ലാനുകൾ അവിടെ, നിങ്ങളുടെ അക്കൗണ്ടിൽ സൂക്ഷിക്കുന്നു; ആ സെർവർ നടത്തുന്നയാളാണ് അവയുടെ ഉത്തരവാദി. planco.onrender.com-ലെ പൊതു പരീക്ഷണ പതിപ്പ് Render-ൽ പ്രവർത്തിക്കുന്നു, ഡാറ്റാബേസ് Neon-ൽ (രണ്ടും സിംഗപ്പൂരിൽ), Cloudflare വഴി നിങ്ങളിലെത്തുന്നു; സേവനം നടത്താൻ മാത്രമാണ് അവർ വിവരങ്ങൾ സൂക്ഷിക്കുന്നതോ കൈമാറുന്നതോ."],
      ["എന്തെല്ലാം സൂക്ഷിക്കുന്നു", "നിങ്ങളുടെ പേര്, ഇമെയിൽ, പാസ്‌വേഡ് (പാസ്‌വേഡ് സാൾട്ട് ചെയ്ത PBKDF2 ഹാഷായി മാത്രം, ടൈപ്പ് ചെയ്തതുപോലെ ഒരിക്കലും അല്ല); പതിപ്പുകളും പഴയപടി ചരിത്രവും ഉൾപ്പെടെ നിങ്ങളുടെ പ്ലാനുകൾ; നിങ്ങൾ അപ്‌ലോഡ് ചെയ്യുന്ന ഡ്രോയിംഗുകളും ഫോട്ടോകളും; സൈറ്റ് പ്രശ്നങ്ങളുടെ ഫോട്ടോകൾ; എന്ത് എപ്പോൾ മാറ്റി എന്നതിന്റെ ചെറിയ രേഖ. നിങ്ങളുടെ സ്വന്തം AI കീ സേവ് ചെയ്താൽ അത് എൻക്രിപ്റ്റ് ചെയ്ത് സൂക്ഷിക്കും, പിന്നീട് ഒരിക്കലും കാണിക്കില്ല."],
      ["പുറത്തേക്ക് അയക്കുന്നത്", "ഇവയിലൊന്ന് ഉപയോഗിച്ചാൽ മാത്രം. സ്കെച്ചോ ഫോട്ടോയോ വായിക്കുമ്പോഴും അസിസ്റ്റന്റിൽ ടൈപ്പ് ചെയ്യുമ്പോഴും ആ ചിത്രമോ വാക്കുകളോ സെർവറിൽ സജ്ജമാക്കിയ AI സേവനത്തിലേക്കോ (ഉദാ. Google Gemini, Groq, Anthropic Claude) പ്രൊഫൈലിൽ നിങ്ങൾ കീ സേവ് ചെയ്ത സേവനത്തിലേക്കോ അയക്കുന്നു; ആ സേവനത്തിന്റെ സ്വകാര്യതാ നിബന്ധനകൾ ബാധകം. സൗജന്യ കീ ആണെങ്കിൽ ലഭിക്കുന്നത് ആ സേവനം സ്വന്തം ഉൽപ്പന്നങ്ങൾ മെച്ചപ്പെടുത്താൻ ഉപയോഗിച്ചേക്കാം (Gemini-യുടെ സൗജന്യ പ്ലാനിനെക്കുറിച്ച് Google അങ്ങനെ പറയുന്നു). AI കീ ഇല്ലെങ്കിൽ ഒന്നും അയക്കില്ല; അളവുകൾ നിങ്ങൾ ടൈപ്പ് ചെയ്യുന്നു. ലൊക്കേഷൻ മാപ്പ് Google Maps ആണ്; നിങ്ങൾ തിരയുന്ന സ്ഥലം Google-ന് ലഭിക്കും."],
      ["PlanCo ടീമിനുള്ള സന്ദേശങ്ങൾ", "അഭിപ്രായം അയക്കുക (അക്കൗണ്ട് മെനുവിൽ), ഞങ്ങളെ ബന്ധപ്പെടുക (ഹോം പേജിൽ) എന്നിവ നിങ്ങളുടെ സന്ദേശം PlanCo ഉണ്ടാക്കുന്നവർക്ക് അയക്കുന്നു, മറുപടി നൽകാൻ നിങ്ങളുടെ പേരും ഇ-മെയിലും സഹിതം. സന്ദേശങ്ങൾ നിങ്ങളുടെ അക്കൗണ്ടിനൊപ്പം സൂക്ഷിക്കുകയും അതിനൊപ്പം ഇല്ലാതാക്കുകയും ചെയ്യും; ഞങ്ങളെ ബന്ധപ്പെടുക വഴിയുള്ള സന്ദേശം ആവശ്യപ്പെട്ടാൽ ഇല്ലാതാക്കും. പാസ്‌വേഡുകളോ കീകളോ ചേർക്കരുത്."],
      ["പരസ്യമില്ല, ട്രാക്കിംഗില്ല", "PlanCo-യിൽ പരസ്യങ്ങളോ അനലിറ്റിക്സോ ട്രാക്കിംഗ് കുക്കികളോ ഇല്ല. നിങ്ങളുടെ ബ്രൗസർ ലോഗിൻ, ഭാഷ, ചില കാഴ്ച ക്രമീകരണങ്ങൾ (Easy / Advanced, പേപ്പർ വലിപ്പം, AutoCAD പതിപ്പ്) മാത്രം സൂക്ഷിക്കുന്നു."],
      ["പ്ലാൻ പങ്കുവെക്കൽ", "ഷെയർ ലിങ്ക് ഉണ്ടാക്കുക അമർത്തിയാൽ മാത്രമേ പ്ലാൻ പങ്കുവെക്കപ്പെടൂ. ആ ലിങ്ക് ഉള്ള ആർക്കും സൈൻ ഇൻ ചെയ്യാതെ പ്ലാനും 3D-യും കാണാം, മാറ്റാൻ കഴിയില്ല. പേരുകൾ, വിലാസങ്ങൾ, എഞ്ചിനീയറുടെ വിവരങ്ങൾ, സർവേ / പാർസൽ നമ്പറുകൾ, മാപ്പിലെ സ്ഥലം എന്നിവ അവർക്ക് കാണില്ല. പങ്കുവെക്കൽ നിർത്തിയാൽ ലിങ്ക് ഉടൻ പ്രവർത്തനരഹിതമാകും."],
      ["നിങ്ങളുടെ വിവരങ്ങളും ഇല്ലാതാക്കലും", "പ്രൊഫൈലും ക്രമീകരണങ്ങളും പേജിൽ എന്റെ വിവരങ്ങൾ ഡൗൺലോഡ് ചെയ്യുക (അക്കൗണ്ടിലെ എല്ലാം ഒരു ഫയലായി), അക്കൗണ്ട് ഇല്ലാതാക്കുക (എല്ലാ പ്ലാനുകളും പതിപ്പുകളും ഫയലുകളും ഫോട്ടോകളും ഷെയർ ലിങ്കുകളും സഹിതം; തിരിച്ചെടുക്കാനാവില്ല) എന്നിവയുണ്ട്. ഒരു പ്ലാൻ മാത്രം ഇല്ലാതാക്കാൻ എന്റെ വീട് പ്ലാനുകളിൽ നിന്ന് മായ്ക്കുക. പാസ്‌വേഡ് മറന്നാൽ സൈൻ ഇൻ പേജിലെ പാസ്‌വേഡ് മറന്നോ? ഒരു മണിക്കൂർ പ്രവർത്തിക്കുന്ന ലിങ്ക് ഇമെയിൽ ചെയ്യും; ഇമെയിൽ സേവനം ഇല്ലെങ്കിൽ ഈ PlanCo നടത്തുന്നയാൾക്ക് റീസെറ്റ് ചെയ്യാം."],
    ],
  },
};

const TERMS: Record<"en" | "ml", { title: string; sections: Section[] }> = {
  en: {
    title: "Terms of use",
    sections: [
      ["Drafts, not approvals", "PlanCo makes draft drawings. A registered engineer, architect or licensee must check them, sign them and submit them on K-SMART. PlanCo does not submit anything to any authority."],
      ["Rule checks are a help", "Checks against KPBR and KMBR 2019 (as amended on 29 October 2025) show the rule they come from. They can be incomplete or out of date, and the local body's decision is what counts."],
      ["Vastu is guidance", "The Vastu card shows common, traditional guidance. Schools and families differ; it is never a requirement and the app never changes the plan for it."],
      ["Estimates are estimates", "Costs, fees, cess and property tax are worked out from typical rates. Your contractor and the local body set the real figures."],
      ["AI can misread", "Every value the AI reads from a drawing is shown for you to check before it is used. Check the sizes against the drawing."],
      ["Your drawings are yours", "You own the plans you make and the drawings you upload. Upload only drawings you have the right to use."],
      ["No warranty", "PlanCo is provided as it is, without a warranty. Check every drawing with a professional before you build."],
    ],
  },
  ml: {
    title: "ഉപയോഗ നിബന്ധനകൾ",
    sections: [
      ["കരട്, അംഗീകാരമല്ല", "PlanCo കരട് ഡ്രോയിംഗുകൾ ഉണ്ടാക്കുന്നു. രജിസ്റ്റേർഡ് എഞ്ചിനീയറോ ആർക്കിടെക്റ്റോ ലൈസൻസിയോ അവ പരിശോധിച്ച് ഒപ്പിട്ട് K-SMART-ൽ സമർപ്പിക്കണം. PlanCo ഒരു അധികാരിക്കും ഒന്നും സമർപ്പിക്കുന്നില്ല."],
      ["നിയമ പരിശോധന ഒരു സഹായം", "KPBR, KMBR 2019 പരിശോധനകൾ ഏത് നിയമത്തിൽ നിന്നാണെന്ന് കാണിക്കുന്നു. അവ അപൂർണ്ണമോ പഴയതോ ആകാം; തദ്ദേശ സ്ഥാപനത്തിന്റെ തീരുമാനമാണ് അന്തിമം."],
      ["വാസ്തു ഒരു നിർദ്ദേശം", "വാസ്തു കാർഡ് സാധാരണ പരമ്പരാഗത നിർദ്ദേശങ്ങൾ കാണിക്കുന്നു. ശൈലികളും കുടുംബങ്ങളും വ്യത്യസ്തം; ഇത് ഒരിക്കലും നിർബന്ധമല്ല, ഇതിനായി ആപ്പ് പ്ലാൻ മാറ്റുന്നില്ല."],
      ["എസ്റ്റിമേറ്റുകൾ ഏകദേശം", "ചെലവ്, ഫീസ്, സെസ്, കെട്ടിട നികുതി എന്നിവ സാധാരണ നിരക്കുകളിൽ നിന്ന് കണക്കാക്കുന്നു. യഥാർത്ഥ തുക കോൺട്രാക്ടറും തദ്ദേശ സ്ഥാപനവും നിശ്ചയിക്കുന്നു."],
      ["AI തെറ്റായി വായിക്കാം", "ഡ്രോയിംഗിൽ നിന്ന് AI വായിക്കുന്ന ഓരോ മൂല്യവും ഉപയോഗിക്കുന്നതിന് മുമ്പ് നിങ്ങൾക്ക് പരിശോധിക്കാൻ കാണിക്കുന്നു. അളവുകൾ ഡ്രോയിംഗുമായി ഒത്തുനോക്കുക."],
      ["ഡ്രോയിംഗുകൾ നിങ്ങളുടേത്", "നിങ്ങൾ ഉണ്ടാക്കുന്ന പ്ലാനുകളും അപ്‌ലോഡ് ചെയ്യുന്ന ഡ്രോയിംഗുകളും നിങ്ങളുടേതാണ്. ഉപയോഗിക്കാൻ അവകാശമുള്ള ഡ്രോയിംഗുകൾ മാത്രം അപ്‌ലോഡ് ചെയ്യുക."],
      ["വാറന്റി ഇല്ല", "PlanCo ഉള്ളതുപോലെ നൽകുന്നു, വാറന്റി ഇല്ല. പണി തുടങ്ങുന്നതിന് മുമ്പ് ഓരോ ഡ്രോയിംഗും ഒരു പ്രൊഫഷണലിനെക്കൊണ്ട് പരിശോധിപ്പിക്കുക."],
    ],
  },
};

/** #/privacy and #/terms: readable signed in or out. */
export function LegalPage({ kind }: { kind: "privacy" | "terms" }) {
  const [lang, , t] = useLang();
  const page = (kind === "privacy" ? PRIVACY : TERMS)[lang];
  return (
    <div className="brand land legal-page">
      <header className="land-nav">
        <div className="land-nav-in">
          <a className="land-logo" href="#/" aria-label={t("appName")}><span className="brand-badge" aria-hidden>P</span><span className="land-logo-text">{t("appName")}</span></a>
          <div className="land-auth"><GuestSettings /></div>
        </div>
      </header>
      <main className="legal">
        <a className="small" href="#/">← {lang === "ml" ? "ഹോം പേജിലേക്ക്" : "Back to the home page"}</a>
        <h1 className="brand-h2">{page.title}</h1>
        <p className="small muted">{lang === "ml" ? "അവസാനം പുതുക്കിയത്" : "Last updated"}: {UPDATED}</p>
        {page.sections.map(([h, p]) => <section key={h}><h2>{h}</h2><p>{p}</p></section>)}
        <p className="small muted"><a href={kind === "privacy" ? "#/terms" : "#/privacy"}>
          {kind === "privacy" ? TERMS[lang].title : PRIVACY[lang].title}</a></p>
      </main>
    </div>
  );
}
