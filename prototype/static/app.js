/* Solizac AI prototype — vanilla JS, no build step. */
"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

const state = {
  sessionId: localStorage.getItem("solizac.session"),
  language: localStorage.getItem("solizac.lang") || "en",
  messages: [],
  memories: [],
  device: null,
  scenarios: [],
  backend: null,
  attachments: null,
  auth: null,
  micPermission: "unknown",
  file: null,
  attachmentId: null,
  attachmentMeta: null,
  persona: null,
  user: null,
  guestName: localStorage.getItem("solizac.guestName") || "",
  guestNameSkipped: localStorage.getItem("solizac.guestNameSkipped") === "1",
  authStatus: null,
  pendingEmail: null,
  registrationToken: null,
  resendTimer: null,
  resendLeft: 0,
  authView: null,
  grants: [],
  audit: [],
  busy: false,
  trustTab: "audit",
  deviceTab: "inbox",
  callTimer: null,
  callSeconds: 0,
  callConnectTimer: null,
  callMode: null,
  inCall: false,
  callConsentGranted: false,
  recorder: null,
  recChunks: [],
  recStream: null,
  recMime: "",
  recording: false,
  recTimer: null,
  toastTimer: null,
};

const chat = $("#chat");
const scenarioStrip = $(".scenario-strip");
const input = $("#input");
const sendBtn = $("#sendBtn");
const scenariosEl = $("#scenarios");
const trustSheet = $("#trustSheet");
const deviceSheet = $("#deviceSheet");
const trustBody = $("#trustBody");
const deviceBody = $("#deviceBody");
const sidebar = $("#sidebar");
const sidebarBackdrop = $("#sidebarBackdrop");
const menuBtn = $("#menuBtn");
const sidebarCloseBtn = $("#sidebarCloseBtn");
const sidebarMedia = window.matchMedia("(max-width: 900px)");
const langBtn = $("#langBtn");
const langMenu = $("#langMenu");
const langLabel = $("#langLabel");
const authLang = $("#authLang");
const engineBadge = $("#engineBadge");
const engineDot = $("#engineDot");
const engineLabel = $("#engineLabel");
const attachBtn = $("#attachBtn");
const fileInput = $("#fileInput");
const micBtn = $("#micBtn");
const voiceCallBtn = $("#voiceCallBtn");
const callTalkBtn = $("#callTalkBtn");
const callPill = $("#callPill");
const callTranscript = $("#callTranscript");
const callConsentRow = $("#callConsentRow");
const callConsent = $("#callConsent");
const callConsentText = $("#callConsentText");
const callNote = $("#callNote");
const attachTray = $("#attachTray");
const attachName = $("#attachName");
const attachMeta = $("#attachMeta");
const attachIconUse = $("#attachIconUse");
const attachRemove = $("#attachRemove");
const attachConsentRow = $("#attachConsentRow");
const attachConsent = $("#attachConsent");
const attachConsentText = $("#attachConsentText");
const personaLabel = $("#personaLabel");
const signOutBtn = $("#signOutBtn");
const authGate = $("#authGate");
const authBubble = $("#authBubble");
const authSub = $("#authSub");
const authActions = $("#authActions");
const authAlt = $("#authAlt");
const emailForm = $("#emailForm");
const emailInput = $("#emailInput");
const emailStartBtn = $("#emailStartBtn");
const codeForm = $("#codeForm");
const codeInput = $("#codeInput");
const codeTarget = $("#codeTarget");
const codeHint = $("#codeHint");
const codeVerifyBtn = $("#codeVerifyBtn");
const codeResendBtn = $("#codeResendBtn");
const codeBackBtn = $("#codeBackBtn");
const nameForm = $("#nameForm");
const nameInput = $("#nameInput");
const nameSubmitBtn = $("#nameSubmitBtn");
const nameBackBtn = $("#nameBackBtn");
const googleSignIn = $("#googleSignIn");
const devSignIn = $("#devSignIn");
const demoSignIn = $("#demoSignIn");
const authDivider = $("#authDivider");
const authDemoNote = $("#authDemoNote");
const authError = $("#authError");
const authFine = $("#authFine");
const micBanner = $("#micBanner");
const micBannerText = $("#micBannerText");
const micRetryBtn = $("#micRetryBtn");
const micDismissBtn = $("#micDismissBtn");
const toastEl = $("#toast");
const themeBtn = $("#themeBtn");
const themeColor = $("#themeColor");

const LANG_LABELS = { en: "EN", sw: "SW", lg: "LG", fr: "FR" };

function applyTheme(theme) {
  const dark = theme === "dark";
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  localStorage.setItem("solizac.theme", dark ? "dark" : "light");
  if (themeColor) {
    themeColor.content = dark ? "#0D0E12" : "#FAF8F5";
  }
  updateThemeControl();
}

function updateThemeControl() {
  if (!themeBtn) return;
  // This button's label is state, not static copy: it must always announce the
  // theme the user will get next, in the language currently on screen.
  const dark = document.documentElement.dataset.theme === "dark";
  themeBtn.setAttribute("aria-label", dark ? t("nav.lightMode") : t("nav.darkMode"));
  themeBtn.title = dark ? t("nav.lightShort") : t("nav.darkShort");
  themeBtn.setAttribute("aria-pressed", dark ? "true" : "false");
}

if (themeBtn) {
  themeBtn.addEventListener("click", () => {
    applyTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
  });
}
const LANG_PLACEHOLDERS = {
  en: "Ask Solizac anything…",
  sw: "Uliza Solizac chochote…",
  lg: "Buuza Solizac ekintu kyonna…",
  fr: "Demandez à Solizac…",
};

/* --------------------------------------------------------------------- i18n
 * The interface follows the same language switch as the assistant. Only the
 * strings a user can see are listed here; missing keys fall back to English so
 * a half-finished translation can never blank out a control. French is the
 * fully translated locale; Swahili and Luganda keep the English chrome and
 * localise the conversation itself.
 */
const UI_TEXT = {
  "auth.checking": { en: "Checking your session…", fr: "Vérification de votre session…" },
  "auth.oneMoment": { en: "One moment.", fr: "Un instant." },
  "auth.emailLabel": { en: "Your email", fr: "Votre adresse e-mail" },
  "auth.emailButton": { en: "Email me a code", fr: "Envoyez-moi un code" },
  "auth.sending": { en: "Sending…", fr: "Envoi…" },
  "auth.codeSent": { en: "I sent a six-digit code to {target}.", fr: "J'ai envoyé un code à six chiffres à {target}." },
  "auth.codeSentPrefix": { en: "I sent a six-digit code to", fr: "J'ai envoyé un code à six chiffres à" },
  "auth.codeLabel": { en: "Verification code", fr: "Code de vérification" },
  "auth.verify": { en: "Verify code", fr: "Vérifier le code" },
  "auth.checkingCode": { en: "Checking…", fr: "Vérification…" },
  "auth.resend": { en: "Send another code", fr: "Renvoyer un code" },
  "auth.resendIn": { en: "Send another code ({left}s)", fr: "Renvoyer un code ({left} s)" },
  "auth.otherEmail": { en: "Use a different email", fr: "Utiliser une autre adresse" },
  "auth.nameHint": { en: "You're verified. What should I call you?", fr: "C'est vérifié. Comment dois-je vous appeler ?" },
  "auth.nameLabel": { en: "Your name", fr: "Votre nom" },
  "auth.namePlaceholder": { en: "e.g. Solomon", fr: "ex. Solomon" },
  "auth.create": { en: "Create my account", fr: "Créer mon compte" },
  "auth.creating": { en: "Creating…", fr: "Création…" },
  "auth.startOver": { en: "Start over", fr: "Recommencer" },
  "auth.or": { en: "or", fr: "ou" },
  "auth.google": { en: "Continue with Google", fr: "Continuer avec Google" },
  "auth.dev": { en: "Continue locally (dev)", fr: "Continuer en local (dev)" },
  "auth.demo": { en: "Try the demo — no sign-in", fr: "Essayer la démo — sans connexion" },
  "auth.demoNote": {
    en: "Demo workspace with fictional sample data. It is temporary and resets when this preview restarts.",
    fr: "Espace de démonstration avec des données fictives. Il est temporaire et se réinitialise au redémarrage de l'aperçu.",
  },
  "auth.demoOnlySub": {
    en: "No sign-up needed on this preview. Try the demo below.",
    fr: "Aucune inscription requise sur cet aperçu. Essayez la démo ci-dessous.",
  },
  "auth.fine": {
    en: "No password. Your account is created after a verified sign-in, and every chat stays in your own workspace.",
    fr: "Pas de mot de passe. Votre compte est créé après une connexion vérifiée, et chaque conversation reste dans votre espace personnel.",
  },
  "auth.welcome": { en: "Welcome to Solizac.", fr: "Bienvenue sur Solizac." },
  "auth.subEmail": {
    en: "No password. Tell me your email and I'll send a six-digit code.",
    fr: "Pas de mot de passe. Donnez-moi votre e-mail et j'envoie un code à six chiffres.",
  },
  "auth.notReady": { en: "Sign in is not set up yet", fr: "La connexion n'est pas encore configurée" },
  "auth.notReadySub": {
    en: "The owner needs to add email or Google credentials.",
    fr: "Le propriétaire doit ajouter les identifiants e-mail ou Google.",
  },
  "auth.unavailable": { en: "Sign in unavailable", fr: "Connexion indisponible" },
  "auth.serverDown": { en: "The server is not answering. Please try again.", fr: "Le serveur ne répond pas. Veuillez réessayer." },
  "auth.checkInbox": { en: "Check your inbox.", fr: "Consultez votre boîte de réception." },
  "auth.oneLast": { en: "One last thing.", fr: "Une dernière chose." },
  "auth.openingGoogle": { en: "Opening Google…", fr: "Ouverture de Google…" },
  "auth.chooseAccount": { en: "Choose the account you want to use.", fr: "Choisissez le compte à utiliser." },
  "auth.error": { en: "Something went wrong. Please try again.", fr: "Une erreur est survenue. Veuillez réessayer." },
  "auth.debugCode": { en: "Local test code: {code}", fr: "Code de test local : {code}" },
  "auth.useMethod": { en: "Use one of the verified sign-in methods below.", fr: "Utilisez l'une des méthodes de connexion vérifiées ci-dessous." },
  "auth.notConfigured": { en: "Sign-in is not configured on this server yet. Add SMTP settings or Google OAuth keys.", fr: "La connexion n'est pas encore configurée sur ce serveur. Ajoutez les réglages SMTP ou les clés Google OAuth." },
  "auth.emailMissing": { en: "Email codes aren't configured on this server yet. Use Google, or ask the owner to add SMTP settings.", fr: "Les codes par e-mail ne sont pas encore configurés sur ce serveur. Utilisez Google, ou demandez au propriétaire d'ajouter les réglages SMTP." },
  "auth.codeExpires": { en: "I sent a six-digit code to {target}. It expires in {minutes} minutes.", fr: "J'ai envoyé un code à six chiffres à {target}. Il expire dans {minutes} minutes." },
  "auth.enterEmail": { en: "Enter the email address you want to use.", fr: "Saisissez l'adresse e-mail que vous voulez utiliser." },
  "auth.enterCode": { en: "Enter the six-digit code from the email.", fr: "Saisissez le code à six chiffres reçu par e-mail." },
  "auth.requestNew": { en: "Request a new code for your email address.", fr: "Demandez un nouveau code pour votre adresse e-mail." },
  "auth.couldNotFinish": { en: "I couldn't finish the sign-in. Please start again.", fr: "Je n'ai pas pu terminer la connexion. Veuillez recommencer." },
  "auth.emailVerified": { en: "Your email is verified. What should I call you?", fr: "Votre e-mail est vérifié. Comment dois-je vous appeler ?" },
  "auth.tellName": { en: "Tell me the name you want me to use.", fr: "Dites-moi le nom que je dois utiliser." },
  "auth.expired": { en: "That verification expired. Request a new code.", fr: "Cette vérification a expiré. Demandez un nouveau code." },
  "auth.couldNotSignOut": { en: "Couldn't sign out. Check your connection and try again.", fr: "Impossible de vous déconnecter. Vérifiez votre connexion et réessayez." },
  "auth.couldNotReach": { en: "I couldn't reach the server.", fr: "Je n'ai pas pu joindre le serveur." },
  "auth.signInFailed": { en: "Sign-in failed ({status}).", fr: "La connexion a échoué ({status})." },
  "auth.checkFailed": { en: "Sign-in check failed ({status}).", fr: "La vérification de connexion a échoué ({status})." },
  "auth.requestFailed": { en: "Request failed ({status}).", fr: "La requête a échoué ({status})." },
  "auth.invalidValue": { en: "That value isn't valid.", fr: "Cette valeur n'est pas valide." },
  "auth.googleNotConfigured": { en: "Google sign-in isn't configured on this server yet. Add the Google OAuth client ID and secret, then try again.", fr: "La connexion Google n'est pas encore configurée sur ce serveur. Ajoutez l'identifiant et le secret OAuth Google, puis réessayez." },
  "auth.googleCancelled": { en: "Sign-in was cancelled. You can try again whenever you're ready.", fr: "La connexion a été annulée. Vous pouvez réessayer quand vous voulez." },
  "auth.googleState": { en: "That sign-in link expired. Please start again.", fr: "Ce lien de connexion a expiré. Veuillez recommencer." },
  "auth.googleFailed": { en: "Google couldn't complete the sign-in. Please try again.", fr: "Google n'a pas pu terminer la connexion. Veuillez réessayer." },
  "auth.googleUnavailable": { en: "Google is temporarily unavailable. Please try again in a moment.", fr: "Google est temporairement indisponible. Veuillez réessayer dans un instant." },
  "auth.rateLimited": { en: "Too many attempts. Wait a minute, then try again.", fr: "Trop de tentatives. Attendez une minute, puis réessayez." },

  "nav.menu": { en: "Menu", fr: "Menu" },
  "nav.about": { en: "About Solizac", fr: "À propos de Solizac" },
  "nav.conversation": { en: "Conversation", fr: "Conversation" },
  "nav.openMenu": { en: "Open menu", fr: "Ouvrir le menu" },
  "nav.closeMenu": { en: "Close menu", fr: "Fermer le menu" },
  "nav.workspace": { en: "Workspace", fr: "Espace" },
  "nav.trust": { en: "Trust Center", fr: "Centre de confiance" },
  "nav.signOut": { en: "Sign out", fr: "Se déconnecter" },
  "nav.darkMode": { en: "Switch to dark mode", fr: "Passer en mode sombre" },
  "nav.lightMode": { en: "Switch to light mode", fr: "Passer en mode clair" },
  "nav.darkShort": { en: "Dark mode", fr: "Mode sombre" },
  "nav.lightShort": { en: "Light mode", fr: "Mode clair" },
  "app.title": { en: "Solizac AI — your day, sorted", fr: "Solizac AI — votre journée, organisée" },
  "engine.demo": { en: "Demo engine", fr: "Moteur démo" },
  "engine.fallback": { en: "Demo fallback", fr: "Repli démo" },
  "engine.degraded": { en: "Solizac Teacher · local fallback", fr: "Solizac Teacher · repli local" },
  "engine.degradedDetail": {
    en: "Solizac Teacher is configured but not currently serving. Replies come from the local composer until the model recovers.",
    fr: "Solizac Teacher est configuré mais ne répond pas pour le moment. Les réponses viennent du composeur local jusqu'au rétablissement du modèle.",
  },
  "engine.model": { en: "Model", fr: "Modèle" },
  "engine.status": { en: "Engine status", fr: "État du moteur" },

  "side.assistant": { en: "Your assistant", fr: "Votre assistant" },
  "side.hi": { en: "Hi, I'm Solizac 👋", fr: "Bonjour, je suis Solizac 👋" },
  "side.intro": {
    en: "I chat, remember what you choose, help you think and draft. I can also read a document, image or voice note when you ask — and I ask before anything goes to a cloud model.",
    fr: "Je discute, je retiens ce que vous choisissez, je vous aide à réfléchir et à rédiger. Je peux aussi lire un document, une image ou une note vocale sur demande — et je demande toujours avant d'envoyer quoi que ce soit à un modèle cloud.",
  },
  "side.note": { en: "Runs in your browser — no install.", fr: "Fonctionne dans votre navigateur — aucune installation." },
  "side.trustKicker": { en: "Trust by design", fr: "La confiance par conception" },
  "side.permCards": { en: "Permission cards before any workspace action", fr: "Des cartes de permission avant chaque action" },
  "side.public": { en: "Only short public questions leave your browser", fr: "Seules de courtes questions publiques quittent votre navigateur" },
  "side.audit": { en: "Local audit trail, revocable grants", fr: "Journal d'audit local, autorisations révocables" },
  "side.openWorkspace": { en: "Open workspace", fr: "Ouvrir l'espace de travail" },
  "side.openTrust": { en: "Open Trust Center", fr: "Ouvrir le Centre de confiance" },
  "side.footer": { en: "Private to your account · you choose what leaves your browser", fr: "Privé pour votre compte · vous choisissez ce qui quitte votre navigateur" },

  "composer.attach": { en: "Attach a document", fr: "Joindre un document" },
  "composer.voiceNote": { en: "Record a voice note", fr: "Enregistrer une note vocale" },
  "composer.message": { en: "Message", fr: "Message" },
  "composer.voiceCall": { en: "Start a voice call with Solizac", fr: "Démarrer un appel vocal avec Solizac" },
  "composer.voiceCallTitle": { en: "Voice call with Solizac", fr: "Appel vocal avec Solizac" },
  "composer.send": { en: "Send message", fr: "Envoyer le message" },
  "composer.tryScenario": { en: "Try a scenario", fr: "Essayez un scénario" },
  "composer.scenarios": { en: "Demo scenarios", fr: "Scénarios de démo" },
  "composer.demoData": { en: "demo data", fr: "données de démo" },
  "mic.needed": { en: "Microphone access is needed for voice.", fr: "L'accès au microphone est nécessaire pour la voix." },
  "mic.retry": { en: "Try again", fr: "Réessayer" },
  "mic.dismiss": { en: "Dismiss microphone message", fr: "Masquer le message du microphone" },
  "mic.notFound": { en: "No microphone was found in this browser.", fr: "Aucun microphone n'a été trouvé dans ce navigateur." },
  "mic.busy": { en: "The microphone is busy in another app. Close it, then try again.", fr: "Le microphone est utilisé par une autre application. Fermez-la, puis réessayez." },
  "mic.recordNeeded": { en: "Microphone access is needed to record a voice note.", fr: "L'accès au microphone est nécessaire pour enregistrer une note vocale." },
  "mic.cannotRecord": { en: "This browser cannot record audio. Try Chrome, Edge or Safari over HTTPS.", fr: "Ce navigateur ne peut pas enregistrer l'audio. Essayez Chrome, Edge ou Safari en HTTPS." },
  "mic.insecure": { en: "Voice needs a secure page. Open Solizac over HTTPS (or localhost) and try again.", fr: "La voix nécessite une page sécurisée. Ouvrez Solizac en HTTPS (ou sur localhost) et réessayez." },
  "mic.cannotStart": { en: "This browser cannot start the microphone.", fr: "Ce navigateur ne peut pas démarrer le microphone." },
  "mic.blocked": { en: "Microphone is blocked. Allow it in your browser's site settings, then try again.", fr: "Le microphone est bloqué. Autorisez-le dans les réglages du site, puis réessayez." },
  "mic.nothingRecording": { en: "Nothing is recording.", fr: "Aucun enregistrement n'est en cours." },
  "mic.emptyRecording": { en: "The recording was empty.", fr: "L'enregistrement est vide." },
  "attach.convertUnavailable": { en: "Audio conversion is not available in this browser.", fr: "La conversion audio n'est pas disponible dans ce navigateur." },
  "attach.document": { en: "Document", fr: "Document" },
  "attach.voiceNote": { en: "Voice note", fr: "Note vocale" },
  "attach.image": { en: "Image", fr: "Image" },
  "attach.metaDefault": { en: "Local text only · deleted after analysis window", fr: "Texte local uniquement · supprimé après la fenêtre d'analyse" },
  "attach.limit": { en: "limit {limit}", fr: "limite {limit}" },
  "attach.deletedAfter": { en: "deleted after {minutes} min", fr: "supprimé après {minutes} min" },
  "attach.consentAudio": { en: "Send this recording to {provider} for transcription. It is deleted after the analysis window.", fr: "Envoyer cet enregistrement à {provider} pour transcription. Il est supprimé après la fenêtre d'analyse." },
  "attach.consentImage": { en: "Send this image to {provider} for analysis. It is deleted after the analysis window.", fr: "Envoyer cette image à {provider} pour analyse. Elle est supprimée après la fenêtre d'analyse." },
  "attach.consentDoc": { en: "Send the extracted text to {provider} for analysis. Your original file is not stored.", fr: "Envoyer le texte extrait à {provider} pour analyse. Votre fichier original n'est pas conservé." },
  "attach.uploadFailed": { en: "Attachment failed ({status})", fr: "Échec de la pièce jointe ({status})" },
  "attach.remove": { en: "Remove attachment", fr: "Retirer la pièce jointe" },
  "attach.delete": { en: "Delete", fr: "Supprimer" },

  "sheet.transparency": { en: "Transparency", fr: "Transparence" },
  "sheet.trust": { en: "Trust Center", fr: "Centre de confiance" },
  "sheet.closeTrust": { en: "Close trust center", fr: "Fermer le Centre de confiance" },
  "sheet.workspaceKicker": { en: "Your workspace · demo data only", fr: "Votre espace de travail · données de démo uniquement" },
  "sheet.workspace": { en: "Your workspace", fr: "Votre espace de travail" },
  "sheet.closeWorkspace": { en: "Close workspace", fr: "Fermer l'espace de travail" },
  "tab.audit": { en: "Audit", fr: "Audit" },
  "tab.access": { en: "Access", fr: "Accès" },
  "tab.memory": { en: "Memory", fr: "Mémoire" },
  "tab.account": { en: "Account", fr: "Compte" },
  "tab.inbox": { en: "Inbox", fr: "Boîte de réception" },
  "tab.sent": { en: "Sent", fr: "Envoyés" },
  "tab.notes": { en: "Notes", fr: "Notes" },
  "tab.alarms": { en: "Reminders", fr: "Rappels" },
  "tab.calendar": { en: "Calendar", fr: "Calendrier" },
  "tab.contacts": { en: "Contacts", fr: "Contacts" },

  "welcome.eyebrow": { en: "Local-first · permissioned", fr: "Local d'abord · avec permissions" },
  "welcome.hi": { en: "Hi {name},", fr: "Bonjour {name}," },
  "welcome.ask": {
    en: "How can I help you today?",
    fr: "Comment puis-je vous aider aujourd'hui ?",
  },
  "guest.hello": { en: "Hi, I'm Solizac.", fr: "Bonjour, je suis Solizac." },
  "guest.askName": {
    en: "How should I call you?",
    fr: "Comment dois-je vous appeler ?",
  },
  "guest.nameLabel": { en: "Your name or nickname", fr: "Votre nom ou surnom" },
  "guest.namePlaceholder": { en: "e.g. Solomon", fr: "ex. Solomon" },
  "guest.continue": { en: "Continue", fr: "Continuer" },
  "guest.skip": { en: "Skip for now", fr: "Passer pour l'instant" },
  "guest.localNote": {
    en: "Saved only in this browser. No account needed.",
    fr: "Enregistré uniquement dans ce navigateur. Aucun compte requis.",
  },
  "guest.change": {
    en: "Change what I call you",
    fr: "Modifier le nom utilisé",
  },
  "guest.addName": { en: "Tell me your name", fr: "Dites-moi votre nom" },
  "welcome.introDemo": {
    en: "I can check messages, draft replies, set reminders, add notes, start a voice call, prepare a message draft — or look up simple public facts like “who is the president of Uganda?”. I look those up directly; I just never touch your real private stuff without asking.",
    fr: "Je peux consulter des messages, rédiger des réponses, créer des rappels, ajouter des notes, lancer un appel vocal, préparer un brouillon de message — ou chercher des faits publics simples comme « qui est le président de l'Ouganda ? ». Je les cherche directement, mais je ne touche jamais à vos données privées sans demander.",
  },
  "welcome.intro": {
    en: "I can think with you, remember what you choose, help draft replies, and read a document, image or voice note when you ask. Public facts can be looked up with a citation, and nothing private leaves your workspace without your consent.",
    fr: "Je peux réfléchir avec vous, retenir ce que vous choisissez, aider à rédiger des réponses et lire un document, une image ou une note vocale sur demande. Les faits publics sont cités, et rien de privé ne quitte votre espace sans votre consentement.",
  },
  "welcome.ollama": { en: "Local model connected", fr: "Modèle local connecté" },
  "welcome.teacher": { en: "Solizac Teacher connected", fr: "Solizac Teacher connecté" },
  "welcome.solizac": { en: "Solizac API connected", fr: "API Solizac connectée" },
  "welcome.demo": {
    en: "Demo engine · sample replies only, no cloud model connected",
    fr: "Moteur de démo · réponses d'exemple uniquement, aucun modèle cloud connecté",
  },
  "welcome.limited": {
    en: "The AI engine is unavailable right now, so replies may be limited.",
    fr: "Le moteur IA est indisponible pour le moment ; les réponses peuvent être limitées.",
  },
  "welcome.there": { en: "there", fr: "vous" },
  "credit.line": {
    en: "Built by Solomon Sserugo · Uganda",
    fr: "Créé par Solomon Sserugo · Ouganda",
    sw: "Imeundwa na Solomon Sserugo · Uganda",
    lg: "Yakolebwa Solomon Sserugo · Uganda",
  },
  "credit.privacy": { en: "Privacy", fr: "Confidentialité", sw: "Faragha", lg: "Ekyama" },
  "credit.terms": { en: "Terms", fr: "Conditions", sw: "Masharti", lg: "Ebisale" },
  "source.savedCopy": { en: "saved copy", fr: "copie enregistrée" },
  "msg.attachedImage": { en: "Attached image", fr: "Image jointe" },
  "attach.deleted": { en: "deleted", fr: "supprimé" },
  "attach.chars": { en: "chars", fr: "caractères" },

  "perm.consent": { en: "Consent", fr: "Consentement" },
  "perm.needed": { en: "Permission needed", fr: "Permission nécessaire" },
  "perm.approved": { en: "Access approved", fr: "Accès approuvé" },
  "perm.declined": { en: "Request declined", fr: "Demande refusée" },
  "perm.denied": { en: "Denied — nothing was accessed", fr: "Refusé — rien n'a été consulté" },
  "perm.allowedOnce": { en: "Allowed once", fr: "Autorisé une fois" },
  "perm.allowedSession": { en: "Allowed for 15 minutes", fr: "Autorisé pendant 15 minutes" },
  "perm.manage": { en: "Manage access", fr: "Gérer l'accès" },
  "perm.once": { en: "Just this once", fr: "Juste cette fois" },
  "perm.session": { en: "15 minutes", fr: "15 minutes" },
  "perm.no": { en: "No", fr: "Non" },
  "perm.publicQuestion": { en: "Public question", fr: "Question publique" },
  "perm.messagePreview": { en: "Message preview", fr: "Aperçu du message" },
  "perm.to": { en: "To: {to}", fr: "À : {to}" },
  "perm.wikipediaOnly": { en: "Sent to Wikipedia only. No personal data.", fr: "Envoyé uniquement à Wikipédia. Aucune donnée personnelle." },
  "perm.webFoot": {
    en: "Only the public question is sent to Wikipedia. Your messages, contacts and personal data are not included.",
    fr: "Seule la question publique est envoyée à Wikipédia. Vos messages, contacts et données personnelles ne sont pas inclus.",
  },
  "perm.localFoot": { en: "Processed on this laptop. Nothing is uploaded.", fr: "Traité sur cet ordinateur. Rien n'est téléversé." },
  "draft.use": { en: "Use this reply", fr: "Utiliser cette réponse" },
  "draft.replyingTo": { en: "Replying to {from}", fr: "Réponse à {from}" },
  "draft.answering": { en: "Message being answered", fr: "Message auquel je réponds" },
  "draft.savedCopy": { en: "saved copy", fr: "copie enregistrée" },

  "primer.aria": { en: "Voice and file permissions", fr: "Permissions du micro et des fichiers" },
  "primer.head": { en: "Before you use voice or files", fr: "Avant d'utiliser la voix ou les fichiers" },
  "primer.mic": { en: "Microphone", fr: "Microphone" },
  "primer.micHttps": {
    en: "This page needs HTTPS before the browser will allow the microphone. Localhost is the only exception.",
    fr: "Cette page doit être en HTTPS pour que le navigateur autorise le microphone. Seul localhost fait exception.",
  },
  "primer.micBody": {
    en: "Only listens while you record a voice note or talk in a Solizac call. You can revoke it in your browser at any time.",
    fr: "N'écoute que pendant l'enregistrement d'une note vocale ou un appel Solizac. Vous pouvez le révoquer à tout moment dans votre navigateur.",
  },
  "primer.allowMic": { en: "Allow microphone", fr: "Autoriser le microphone" },
  "primer.files": { en: "Files & photos", fr: "Fichiers et photos" },
  "primer.filesBody": {
    en: "The paperclip opens your browser's file picker. Nothing is uploaded until you press send, and cloud analysis needs a separate consent tick each time.",
    fr: "Le trombone ouvre le sélecteur de fichiers du navigateur. Rien n'est téléversé avant l'envoi, et l'analyse cloud nécessite une case de consentement à chaque fois.",
  },
  "primer.gotIt": { en: "Got it", fr: "Compris" },
  "primer.notNow": { en: "Not now", fr: "Pas maintenant" },

  "trust.auditToolbar": { en: "Metadata only — no message bodies, contact details or payloads.", fr: "Métadonnées uniquement — aucun contenu de message, coordonnée ou donnée transmise." },
  "trust.export": { en: "Export", fr: "Exporter" },
  "trust.noActivity": { en: "No activity yet. Every permission and action will appear here.", fr: "Aucune activité pour le moment. Chaque permission et action apparaîtra ici." },
  "trust.browserPerms": { en: "Browser permissions", fr: "Permissions du navigateur" },
  "trust.micNoteDenied": {
    en: "The browser has blocked the microphone. Open this site's permissions in the address bar, allow the microphone, then check again.",
    fr: "Le navigateur a bloqué le microphone. Ouvrez les permissions du site dans la barre d'adresse, autorisez le microphone, puis vérifiez à nouveau.",
  },
  "trust.micNoteInsecure": { en: "The microphone needs a secure page. Open Solizac over HTTPS (or localhost).", fr: "Le microphone nécessite une page sécurisée. Ouvrez Solizac en HTTPS (ou localhost)." },
  "trust.micNoteUnsupported": { en: "This browser does not expose microphone recording. Try Chrome, Edge or Safari.", fr: "Ce navigateur n'expose pas l'enregistrement du microphone. Essayez Chrome, Edge ou Safari." },
  "trust.micNoteOk": { en: "Used only while you record a voice note or talk in a Solizac call. The browser keeps the final say.", fr: "Utilisé uniquement pendant une note vocale ou un appel Solizac. Le navigateur garde le dernier mot." },
  "trust.checkAgain": { en: "Check again", fr: "Vérifier à nouveau" },
  "trust.filePicker": { en: "File picker", fr: "Sélecteur de fichiers" },
  "trust.filesNote": {
    en: "The paperclip opens your browser's file picker. A file is uploaded only when you press send; documents are text-extracted on the server and the original bytes are not kept. Nothing goes to a cloud model until you tick its consent box and press send. Files expire after the analysis window.",
    fr: "Le trombone ouvre le sélecteur de fichiers. Un fichier n'est téléversé qu'après l'envoi ; les documents sont convertis en texte sur le serveur et les octets originaux ne sont pas conservés. Rien ne part vers un modèle cloud avant la case de consentement et l'envoi. Les fichiers expirent après la fenêtre d'analyse.",
  },
  "trust.scoped": { en: "Access is scoped, time-bounded and revocable. Revoking is immediate.", fr: "L'accès est limité, temporaire et révocable. La révocation est immédiate." },
  "trust.noAccess": { en: "No active access. Solizac will ask again next time.", fr: "Aucun accès actif. Solizac redemandera la prochaine fois." },
  "trust.noMemories": { en: "No memories yet. Ask Solizac to remember a preference.", fr: "Aucune mémoire pour le moment. Demandez à Solizac de retenir une préférence." },
  "trust.memoryNote": { en: "Solizac remembers what you ask it to and the rules you teach it. Delete anything, anytime.", fr: "Solizac retient ce que vous lui demandez et les règles que vous lui apprenez. Supprimez ce que vous voulez, quand vous voulez." },
  "trust.resetBody": {
    en: "Reset returns the demo workspace and the consent history to the seeded example. It never touches real data.",
    fr: "La réinitialisation remet l'espace de démo et l'historique de consentement à l'exemple initial. Elle ne touche jamais aux données réelles.",
  },
  "trust.reset": { en: "Reset demo data", fr: "Réinitialiser les données de démo" },
  "trust.resetConfirm": {
    en: "Reset the demo workspace, chat and consent history? This never touches real data.",
    fr: "Réinitialiser l'espace de démo, la conversation et l'historique de consentement ? Cela ne touche jamais aux données réelles.",
  },
  "trust.revoke": { en: "Revoke", fr: "Révoquer" },
  "trust.expires": { en: "Expires {time}", fr: "Expire à {time}" },
  "trust.oneTime": { en: "One-time access", fr: "Accès unique" },
  "trust.memoryDeleted": { en: "Memory deleted.", fr: "Mémoire supprimée." },
  "trust.accessRevoked": { en: "Access revoked. I'll ask again next time.", fr: "Accès révoqué. Je redemanderai la prochaine fois." },
  "trust.micName": { en: "Microphone", fr: "Microphone" },
  "trust.filesName": { en: "Files & photos", fr: "Fichiers et photos" },
  "trust.allowed": { en: "Allowed", fr: "Autorisé" },
  "trust.grantSession": { en: "15 min", fr: "15 min" },
  "trust.grantOnce": { en: "once", fr: "une fois" },
  "trust.expiresAt": { en: "Expires {time}", fr: "Expire à {time}" },
  "account.exportBody": {
    en: "Download a JSON copy of your account, workspaces, messages, memories and audit history. Sign-in tokens and one-time codes are security material and are not included.",
    fr: "Téléchargez une copie JSON de votre compte, de vos espaces, messages, mémoires et historique d'audit. Les jetons de connexion et les codes à usage unique sont des éléments de sécurité et ne sont pas inclus.",
  },
  "account.export": { en: "Download my data", fr: "Télécharger mes données" },
  "account.deleteKicker": { en: "Danger zone", fr: "Zone sensible" },
  "account.deleteBody": {
    en: "Deleting your account permanently removes your workspaces, chats, memories, grants and audit history. This cannot be undone.",
    fr: "La suppression de votre compte efface définitivement vos espaces, conversations, mémoires, autorisations et historique d'audit. Cette action est irréversible.",
  },
  "account.retention": {
    en: "Deletion is immediate in the live app. Verified disaster-recovery snapshots can keep a copy until they age out of the retention window (seven days with the default settings); they are never used to reopen an account.",
    fr: "La suppression est immédiate dans l'application active. Les instantanés vérifiés conservés pour la reprise après sinistre peuvent garder une copie jusqu'à leur expiration (sept jours avec les réglages par défaut) ; ils ne servent jamais à rouvrir un compte.",
  },
  "account.deleteConfirmLabel": {
    en: "Type {word} to confirm",
    fr: "Tapez {word} pour confirmer",
  },
  "account.deleteConfirmWord": { en: "DELETE", fr: "SUPPRIMER" },
  "account.delete": { en: "Delete my account", fr: "Supprimer mon compte" },
  "account.deleteFailed": {
    en: "The account could not be deleted. Nothing was removed.",
    fr: "Le compte n'a pas pu être supprimé. Rien n'a été effacé.",
  },
  "memory.rule": { en: "rule", fr: "règle" },
  "memory.deleteAria": { en: "Delete memory", fr: "Supprimer la mémoire" },
  "audit.mode": { en: "mode: {mode}", fr: "mode : {mode}" },
  "audit.count": { en: "{count} item(s)", fr: "{count} élément(s)" },
  "audit.error": { en: "error: {error}", fr: "erreur : {error}" },

  "device.opening": { en: "Opening your workspace…", fr: "Ouverture de votre espace…" },
  "device.none": { en: "No workspace data available.", fr: "Aucune donnée d'espace de travail disponible." },
  "device.demoBanner": { en: "Demo workspace — these messages, notes and contacts are fictional.", fr: "Espace de démo — ces messages, notes et contacts sont fictifs." },
  "device.unread": { en: "Unread", fr: "Non lu" },
  "device.sent": { en: "Sent", fr: "Envoyé" },
  "device.to": { en: "To {name}", fr: "À {name}" },
  "device.inboxEmpty": { en: "Inbox empty.", fr: "Boîte de réception vide." },
  "device.nothingSent": { en: "Nothing sent yet.", fr: "Rien d'envoyé pour le moment." },
  "device.noNotes": { en: "No notes yet.", fr: "Aucune note pour le moment." },
  "device.noReminders": { en: "No reminders set.", fr: "Aucun rappel défini." },
  "device.nothingScheduled": { en: "Nothing scheduled.", fr: "Rien de planifié." },
  "device.noContacts": { en: "No contacts.", fr: "Aucun contact." },
  "device.contactFallback": { en: "contact", fr: "contact" },
  "device.noNumber": { en: "no number", fr: "aucun numéro" },
  "device.yourWorkspace": { en: "Your workspace", fr: "Votre espace de travail" },
  "device.workspaceOf": { en: "{name}'s workspace", fr: "Espace de {name}" },
  "device.minutes": { en: "{count} min", fr: "{count} min" },

  "call.demo": { en: "Demo call", fr: "Appel démo" },
  "call.solizac": { en: "Solizac voice", fr: "Voix Solizac" },
  "call.calling": { en: "Calling…", fr: "Appel en cours…" },
  "call.connected": { en: "Connected", fr: "Connecté" },
  "call.connectedAt": { en: "Connected · {time}", fr: "Connecté · {time}" },
  "call.connecting": { en: "Connecting…", fr: "Connexion…" },
  "call.tapMic": { en: "Tap the mic to speak", fr: "Touchez le micro pour parler" },
  "call.transcribing": { en: "Transcribing…", fr: "Transcription…" },
  "call.listening": { en: "Listening…", fr: "Écoute…" },
  "call.voiceToVoice": { en: "Voice to voice · in this browser", fr: "Voix à voix · dans ce navigateur" },
  "call.noReal": { en: "No real call is placed.", fr: "Aucun appel réel n'est passé." },
  "call.consent": { en: "Allow {provider} to transcribe this call. Audio is deleted after the analysis window.", fr: "Autoriser {provider} à transcrire cet appel. L'audio est supprimé après la fenêtre d'analyse." },
  "call.voiceNote": { en: "Voice to voice. Nothing is recorded until you tap the mic.", fr: "Voix à voix. Rien n'est enregistré avant que vous touchiez le micro." },
  "call.unknown": { en: "Unknown", fr: "Inconnu" },
  "call.transcribeError": { en: "Could not transcribe the call audio.", fr: "Impossible de transcrire l'audio de l'appel." },
  "call.tickConsent": { en: "Tick the call consent box before speaking.", fr: "Cochez la case de consentement avant de parler." },
  "call.talk": { en: "Talk", fr: "Parler" },
  "call.end": { en: "End call", fr: "Terminer l'appel" },
  "draft.sendTitle": { en: "Sending requires a separate permission", fr: "L'envoi nécessite une permission distincte" },
  "call.micNeeded": { en: "Microphone access is needed for a voice call.", fr: "L'accès au microphone est nécessaire pour un appel vocal." },

  "draft.kicker": { en: "Message draft · preview only", fr: "Brouillon de message · aperçu uniquement" },
  "draft.channel": { en: "Message draft", fr: "Brouillon de message" },
  "draft.label": { en: "Draft", fr: "Brouillon" },
  "draft.placeholder": { en: "Type a message", fr: "Écrivez un message" },
  "draft.sendNeeds": { en: "Send needs permission", fr: "L'envoi nécessite une permission" },
  "draft.note": {
    en: "Nothing is sent from this preview. Approve a send action in chat when you are ready.",
    fr: "Rien n'est envoyé depuis cet aperçu. Approuvez une action d'envoi dans le chat lorsque vous êtes prêt.",
  },
  "draft.none": { en: "No draft text yet.", fr: "Aucun texte de brouillon pour le moment." },
  "draft.close": { en: "Close draft", fr: "Fermer le brouillon" },

  "toast.repliesIn": { en: "Replies in {name}", fr: "Réponses en {name}" },
  "toast.engineUnavailable": { en: "Engine status unavailable.", fr: "État du moteur indisponible." },
  "toast.demoReset": { en: "Demo data reset.", fr: "Données de démo réinitialisées." },
  "time.yesterday": { en: "Yesterday", fr: "Hier" },
  "micstate.granted": { en: "Allowed", fr: "Autorisé" },
  "micstate.denied": { en: "Blocked", fr: "Bloqué" },
  "micstate.prompt": { en: "Ask when used", fr: "Demande à l'usage" },
  "micstate.insecure": { en: "Needs HTTPS", fr: "HTTPS requis" },
  "micstate.unsupported": { en: "Not supported", fr: "Non pris en charge" },
  "micstate.unknown": { en: "Not checked", fr: "Non vérifié" },
  "audit.sessionStarted": { en: "Session started", fr: "Session démarrée" },
  "audit.permissionRequested": { en: "Permission requested", fr: "Permission demandée" },
  "audit.permissionApproved": { en: "Permission approved", fr: "Permission approuvée" },
  "audit.permissionDenied": { en: "Permission denied", fr: "Permission refusée" },
  "audit.accessRevoked": { en: "Access revoked", fr: "Accès révoqué" },
  "audit.actionCompleted": { en: "Action completed", fr: "Action terminée" },
  "audit.actionFailed": { en: "Action failed", fr: "Action échouée" },
  "audit.actionBlocked": { en: "Action blocked", fr: "Action bloquée" },
  "audit.memorySaved": { en: "Memory saved", fr: "Mémoire enregistrée" },
  "audit.memoryDeleted": { en: "Memory deleted", fr: "Mémoire supprimée" },
  "audit.ruleLearned": { en: "Rule learned", fr: "Règle apprise" },
  "audit.ruleDeleted": { en: "Rule deleted", fr: "Règle supprimée" },
  "call.speaking": { en: "Speaking…", fr: "Lecture…" },
  "call.providerSolizac": { en: "the Solizac API", fr: "l'API Solizac" },
  "call.providerTeacher": { en: "Solizac Teacher", fr: "Solizac Teacher" },
  "call.ended": { en: "Voice call ended", fr: "Appel vocal terminé" },
  "call.endedDemo": { en: "Call ended · demo", fr: "Appel terminé · démo" },
  "draft.newMessage": { en: "New message", fr: "Nouveau message" },
  "draft.noRecent": { en: "No recent messages with {name}.", fr: "Aucun message récent avec {name}." },
  "toast.repliesReady": { en: "Three replies ready. Pick one when you're ready.", fr: "Trois réponses sont prêtes. Choisissez-en une quand vous voulez." },
  "toast.consentTo": { en: "Sending to {provider} needs your consent.", fr: "L'envoi à {provider} nécessite votre consentement." },
  "toast.somethingWrong": { en: "Something went wrong.", fr: "Une erreur est survenue." },
  "toast.nothingAccessed": { en: "Nothing was accessed.", fr: "Rien n'a été consulté." },
  "toast.approved": { en: "Approved — done.", fr: "Approuvé — terminé." },
  "toast.recipientFirst": { en: "Tell me who this reply is for first.", fr: "Dites-moi d'abord à qui cette réponse est destinée." },
  "toast.sentTo": { en: "Sent to {name}.", fr: "Envoyé à {name}." },
  "toast.micAllowed": { en: "Microphone allowed. Voice notes and calls are ready.", fr: "Microphone autorisé. Les notes vocales et les appels sont prêts." },
  "toast.voiceReady": { en: "Voice note ready — press send.", fr: "Note vocale prête — appuyez sur envoyer." },
  "toast.voiceSaveError": { en: "Could not save the voice note.", fr: "Impossible d'enregistrer la note vocale." },
  "toast.recording": { en: "Recording… tap the mic again to stop.", fr: "Enregistrement… touchez à nouveau le micro pour arrêter." },
  "toast.voice60": { en: "Voice note reached 60 seconds.", fr: "La note vocale a atteint 60 secondes." },
  "toast.consentAudio": { en: "Tick the voice-note consent box before sending this recording.", fr: "Cochez la case de consentement de la note vocale avant d'envoyer cet enregistrement." },
  "toast.consentDoc": { en: "Tick the analysis consent box before sending this document.", fr: "Cochez la case de consentement d'analyse avant d'envoyer ce document." },
  "toast.fileTooLarge": { en: "That file is too large. The limit is {limit}.", fr: "Ce fichier est trop volumineux. La limite est de {limit}." },
  "toast.fileFormat": { en: "That format is not supported yet. Use a text, CSV, JSON, Markdown, HTML, PDF, Word .docx, image or audio file.", fr: "Ce format n'est pas encore pris en charge. Utilisez un fichier texte, CSV, JSON, Markdown, HTML, PDF, Word .docx, image ou audio." },
};

function t(key, vars = {}) {
  const entry = UI_TEXT[key];
  const template = (entry && (entry[state.language] || entry.en)) || key;
  return template.replace(/\{(\w+)\}/g, (match, name) =>
    Object.prototype.hasOwnProperty.call(vars, name) ? String(vars[name]) : match
  );
}

function uiLocale() {
  return state.language === "fr" ? "fr-FR" : state.language === "sw" ? "sw-KE" : state.language === "lg" ? "lg-UG" : "en-GB";
}

function applyStaticText() {
  document.querySelectorAll("[data-i18n]").forEach((el) => {
    el.textContent = t(el.dataset.i18n);
  });
  document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
    el.placeholder = t(el.dataset.i18nPlaceholder);
  });
  document.querySelectorAll("[data-i18n-aria-label]").forEach((el) => {
    el.setAttribute("aria-label", t(el.dataset.i18nAriaLabel));
  });
  document.querySelectorAll("[data-i18n-title]").forEach((el) => {
    el.title = t(el.dataset.i18nTitle);
  });
}

const AUDIT_LABELS = {
  "session.started": "audit.sessionStarted",
  "permission.requested": "audit.permissionRequested",
  "permission.approved": "audit.permissionApproved",
  "permission.denied": "audit.permissionDenied",
  "permission.revoked": "audit.accessRevoked",
  "tool.completed": "audit.actionCompleted",
  "tool.failed": "audit.actionFailed",
  "tool.denied": "audit.actionBlocked",
  "memory.saved": "audit.memorySaved",
  "memory.deleted": "audit.memoryDeleted",
  "lesson.saved": "audit.ruleLearned",
  "lesson.deleted": "audit.ruleDeleted",
};

/* --------------------------------------------------------------- helpers */

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  }[char]));
}

function cleanGuestName(value) {
  return String(value ?? "")
    .replace(/[\u0000-\u001f\u007f]/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 40);
}

function guestFirstName() {
  return cleanGuestName(state.guestName).split(" ")[0] || "";
}

function applyGuestName() {
  if (!state.auth?.guest) return;
  const name = cleanGuestName(state.guestName);
  // Until the visitor chooses a name, keep the neutral "Guest" identity the
  // server issued so the account sheet never renders an empty name.
  if (!name) return;
  const first = name.split(" ")[0] || "";
  state.user = {
    ...(state.user || {}),
    name,
    first_name: first,
    guest: true,
  };
  if (state.persona) {
    state.persona = {
      ...state.persona,
      name,
      short_name: first,
    };
  }
}

function updatePersonaLabel() {
  if (!personaLabel) return;
  personaLabel.textContent =
    state.user?.name?.split(" ")[0] ||
    state.user?.first_name ||
    state.persona?.short_name ||
    state.persona?.name ||
    "You";
}

function saveGuestName(value) {
  const name = cleanGuestName(value);
  if (!name) {
    $("#guestNameInput")?.focus();
    return;
  }
  state.guestName = name;
  state.guestNameSkipped = false;
  localStorage.setItem("solizac.guestName", name);
  localStorage.removeItem("solizac.guestNameSkipped");
  applyGuestName();
  updatePersonaLabel();
  renderChat();
  input?.focus();
}

function skipGuestName() {
  state.guestNameSkipped = true;
  localStorage.setItem("solizac.guestNameSkipped", "1");
  renderChat();
  input?.focus();
}

function editGuestName() {
  state.guestNameSkipped = false;
  renderChat();
  requestAnimationFrame(() => $("#guestNameInput")?.focus());
}

function icon(name, className = "icon") {
  return `<svg class="${className}" aria-hidden="true"><use href="#i-${name}"></use></svg>`;
}

function qs(params) {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "") {
      search.set(key, value);
    }
  });
  return search.toString();
}

async function api(path, options = {}) {
  const { headers, ...rest } = options;
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(headers || {}) },
    ...rest,
  });
  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const payload = await response.json();
      if (payload && payload.detail) detail = payload.detail;
    } catch (_) { /* keep default */ }
    const error = new Error(detail);
    error.status = response.status;
    if (response.status === 401) handleUnauthorized();
    throw error;
  }
  return response.json();
}

function fmtTime(iso) {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleTimeString(uiLocale(), { hour: "2-digit", minute: "2-digit" });
}

function fmtDay(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return { day: "--", month: "---" };
  return {
    day: String(date.getDate()).padStart(2, "0"),
    month: date.toLocaleDateString(uiLocale(), { month: "short" }),
  };
}

function relDay(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const now = new Date();
  if (date.toDateString() === now.toDateString()) return fmtTime(iso);
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  if (date.toDateString() === yesterday.toDateString()) return t("time.yesterday");
  return `${date.getDate()} ${date.toLocaleDateString(uiLocale(), { month: "short" })}`;
}

function initials(name) {
  const parts = String(name || "?")
    .replace(/[^A-Za-z0-9\s.'-]/g, "")
    .split(/\s+/)
    .filter((part) => part && !/^(mr|mrs|ms|dr)\.?$/i.test(part));
  return (parts.slice(0, 2).map((part) => part[0]).join("") || "?").toUpperCase();
}

function toast(message) {
  if (!message) return;
  toastEl.textContent = message;
  toastEl.classList.add("show");
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => toastEl.classList.remove("show"), 1900);
}

function speak(text, lang, onEnd) {
  if (!("speechSynthesis" in window)) {
    if (onEnd) onEnd();
    return;
  }
  const clean = String(text || "").trim();
  if (!clean) {
    if (onEnd) onEnd();
    return;
  }
  window.speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(clean);
  // Prefer the regional voice for French so the reply reads naturally; the
  // prefix match still accepts any installed variant (fr-FR, fr-CA, fr-BE).
  const voiceLang = lang === "fr" ? "fr-FR" : lang === "sw" ? "sw" : lang === "lg" ? "lg" : "en";
  const voices = window.speechSynthesis.getVoices() || [];
  const voice =
    voices.find((item) => item.lang === voiceLang) ||
    voices.find((item) => item.lang && item.lang.toLowerCase().startsWith(voiceLang));
  if (voice) utterance.voice = voice;
  utterance.lang = voiceLang;
  utterance.rate = 1;
  utterance.onend = () => { if (onEnd) onEnd(); };
  utterance.onerror = () => { if (onEnd) onEnd(); };
  window.speechSynthesis.speak(utterance);
}

/* ------------------------------------------------------------- recording */

function recorderMime() {
  if (!window.MediaRecorder) return "";
  const options = [
    "audio/webm;codecs=opus",
    "audio/webm",
    "audio/ogg;codecs=opus",
    "audio/mp4",
  ];
  return options.find((mime) => MediaRecorder.isTypeSupported(mime)) || "";
}

function cleanupRecording() {
  if (state.recTimer) {
    clearTimeout(state.recTimer);
    state.recTimer = null;
  }
  if (state.recStream) {
    state.recStream.getTracks().forEach((track) => track.stop());
  }
  state.recorder = null;
  state.recStream = null;
  state.recChunks = [];
  state.recMime = "";
  state.recording = false;
  micBtn?.classList.remove("recording");
  callTalkBtn?.classList.remove("recording");
}

function micErrorMessage(error) {
  if (!window.isSecureContext) {
    return t("mic.insecure");
  }
  const name = error && error.name;
  if (name === "NotAllowedError" || name === "SecurityError") {
    return t("mic.blocked");
  }
  if (name === "NotFoundError" || name === "DevicesNotFoundError") {
    return t("mic.notFound");
  }
  if (name === "NotReadableError" || name === "TrackStartError") {
    return t("mic.busy");
  }
  return (error && error.message) || t("mic.recordNeeded");
}

function showMicBanner(message) {
  if (!micBanner) return;
  if (micBannerText) micBannerText.textContent = message;
  micBanner.hidden = false;
}

function hideMicBanner() {
  if (micBanner) micBanner.hidden = true;
}

const MIC_LABELS = {
  granted: "micstate.granted",
  denied: "micstate.denied",
  prompt: "micstate.prompt",
  insecure: "micstate.insecure",
  unsupported: "micstate.unsupported",
  unknown: "micstate.unknown",
};

async function micPermissionState() {
  if (!window.isSecureContext) return "insecure";
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return "unsupported";
  if (!navigator.permissions || !navigator.permissions.query) return "unknown";
  try {
    const result = await navigator.permissions.query({ name: "microphone" });
    return result.state || "unknown";
  } catch (_) {
    return "unknown";
  }
}

async function refreshMicPermission() {
  state.micPermission = await micPermissionState();
  const label = t(MIC_LABELS[state.micPermission] || MIC_LABELS.unknown);
  const primerState = $("#primerMicState");
  if (primerState) primerState.textContent = label;
  if (state.trustTab === "access" && trustSheet?.classList.contains("open")) {
    renderTrust();
  }
}

async function requestMicrophonePermission() {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    state.micPermission = "unsupported";
    const message = t("mic.cannotRecord");
    showMicBanner(message);
    toast(message);
    return;
  }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    stream.getTracks().forEach((track) => track.stop());
    state.micPermission = "granted";
    hideMicBanner();
    toast(t("toast.micAllowed"));
  } catch (error) {
    const message = micErrorMessage(error);
    state.micPermission = "denied";
    showMicBanner(message);
    toast(message);
  }
  const primerState = $("#primerMicState");
  if (primerState) {
    primerState.textContent = t(MIC_LABELS[state.micPermission] || MIC_LABELS.unknown);
  }
  if (state.trustTab === "access" && trustSheet?.classList.contains("open")) {
    renderTrust();
  }
}

async function startRecording() {
  if (!window.isSecureContext) {
    throw new Error(t("mic.insecure"));
  }
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    throw new Error(t("mic.cannotRecord"));
  }
  if (!window.MediaRecorder) {
    throw new Error(t("mic.cannotRecord"));
  }
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch (error) {
    throw new Error(micErrorMessage(error));
  }
  const mime = recorderMime();
  let recorder;
  try {
    recorder = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
  } catch (error) {
    stream.getTracks().forEach((track) => track.stop());
    throw new Error(t("mic.cannotStart"));
  }
  hideMicBanner();
  const chunks = [];
  recorder.addEventListener("dataavailable", (event) => {
    if (event.data && event.data.size) chunks.push(event.data);
  });
  state.recStream = stream;
  state.recChunks = chunks;
  state.recorder = recorder;
  state.recMime = recorder.mimeType || mime || "audio/webm";
  state.recording = true;
  recorder.start();
  state.recTimer = setTimeout(() => {
    if (!state.recording) return;
    toast(t("toast.voice60"));
    if (state.callMode === "solizac") {
      toggleCallTalk();
    } else {
      toggleMic();
    }
  }, 60000);
}

function stopRecording() {
  return new Promise((resolve, reject) => {
    const recorder = state.recorder;
    if (!recorder) {
      reject(new Error(t("mic.nothingRecording")));
      return;
    }
    recorder.addEventListener("stop", () => {
      const mime = state.recMime || recorder.mimeType || "audio/webm";
      const blob = new Blob(state.recChunks, { type: mime });
      cleanupRecording();
      if (!blob.size) {
        reject(new Error(t("mic.emptyRecording")));
        return;
      }
      resolve(blob);
    }, { once: true });
    try {
      recorder.stop();
    } catch (error) {
      cleanupRecording();
      reject(error);
    }
  });
}

function cancelRecording() {
  const recorder = state.recorder;
  if (recorder && recorder.state !== "inactive") {
    try {
      recorder.stop();
    } catch (_) {
      /* the stream is stopped below either way */
    }
  }
  cleanupRecording();
}

function writeAscii(view, offset, text) {
  for (let i = 0; i < text.length; i += 1) {
    view.setUint8(offset + i, text.charCodeAt(i));
  }
}

async function blobToWav(blob) {
  const AudioCtx = window.AudioContext || window.webkitAudioContext;
  if (!AudioCtx) throw new Error(t("attach.convertUnavailable"));
  const ctx = new AudioCtx();
  try {
    const audio = await ctx.decodeAudioData(await blob.arrayBuffer());
    const channels = audio.numberOfChannels;
    const length = audio.length;
    const samples = new Float32Array(length);
    for (let channel = 0; channel < channels; channel += 1) {
      const data = audio.getChannelData(channel);
      for (let i = 0; i < length; i += 1) {
        samples[i] += data[i] / channels;
      }
    }
    const buffer = new ArrayBuffer(44 + samples.length * 2);
    const view = new DataView(buffer);
    writeAscii(view, 0, "RIFF");
    view.setUint32(4, 36 + samples.length * 2, true);
    writeAscii(view, 8, "WAVE");
    writeAscii(view, 12, "fmt ");
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, audio.sampleRate, true);
    view.setUint32(28, audio.sampleRate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    writeAscii(view, 36, "data");
    view.setUint32(40, samples.length * 2, true);
    let offset = 44;
    for (let i = 0; i < samples.length; i += 1) {
      const sample = Math.max(-1, Math.min(1, samples[i]));
      view.setInt16(offset, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true);
      offset += 2;
    }
    return new Blob([buffer], { type: "audio/wav" });
  } finally {
    if (ctx.close) ctx.close().catch(() => {});
  }
}

function voiceNoteFile(blob, prefix = "voice-note") {
  const stamp = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
  return new File([blob], `${prefix}-${stamp}.wav`, { type: "audio/wav" });
}

function scrollToBottom() {
  requestAnimationFrame(() => {
    const last = chat.lastElementChild;
    if (last) {
      const isLong = (last.textContent || "").length > 260 || !!last.querySelector(".perm-card");
      if (isLong) {
        // Long answers and permission cards should open at their first line,
        // not at the bottom where the beginning is already off-screen. Scroll
        // only the chat box, never an ancestor, or the page layout moves.
        const delta = last.getBoundingClientRect().top - chat.getBoundingClientRect().top;
        chat.scrollTop = Math.max(0, chat.scrollTop + delta - 6);
        return;
      }
    }
    chat.scrollTop = chat.scrollHeight;
  });
}

/* ---------------------------------------------------------------- render */

function markPermissionPrimerSeen() {
  if (state.user?.id) {
    localStorage.setItem(`solizac.permissions.${state.user.id}`, "1");
  }
  renderChat();
}

function permissionPrimerHtml() {  if (!state.user) return "";
  const key = `solizac.permissions.${state.user.id}`;
  if (localStorage.getItem(key) === "1") return "";
  const label = t(MIC_LABELS[state.micPermission] || MIC_LABELS.unknown);
  const blocked = !window.isSecureContext;
  return `
    <section class="permission-primer" aria-label="${t("primer.aria")}">
      <div class="pp-head">
        ${icon("shield")}
        <strong>${t("primer.head")}</strong>
      </div>
      <div class="pp-row">
        <div class="pp-copy">
          <strong>${t("primer.mic")} <span class="perm-state" id="primerMicState">${esc(label)}</span></strong>
          <p>${blocked ? t("primer.micHttps") : t("primer.micBody")}</p>
        </div>
        <button class="small-btn" type="button" data-mic-permit ${blocked ? "disabled" : ""}>${t("primer.allowMic")}</button>
      </div>
      <div class="pp-row">
        <div class="pp-copy">
          <strong>${t("primer.files")}</strong>
          <p>${t("primer.filesBody")}</p>
        </div>
        <button class="small-btn" type="button" data-dismiss-primer>${t("primer.gotIt")}</button>
      </div>
      <button class="pp-dismiss" type="button" data-dismiss-primer>${t("primer.notNow")}</button>
    </section>`;
}

function guestWelcomeHtml() {
  return `
    <div class="welcome welcome-guest">
      <p class="welcome-eyebrow">${t("welcome.eyebrow")}</p>
      <h1>${t("guest.hello")}</h1>
      <p class="welcome-ask">${t("guest.askName")}</p>
      <form class="guest-name-form" id="guestNameForm" autocomplete="off">
        <label class="guest-name-label" for="guestNameInput">${t("guest.nameLabel")}</label>
        <div class="guest-name-row">
          <input class="guest-name-input" id="guestNameInput" name="guestName" type="text" maxlength="40" autocomplete="nickname" value="${esc(cleanGuestName(state.guestName))}" placeholder="${esc(t("guest.namePlaceholder"))}" />
          <button class="guest-name-submit" type="submit">${t("guest.continue")}</button>
        </div>
      </form>
      <button class="guest-name-skip" type="button" data-guest-skip>${t("guest.skip")}</button>
      <p class="guest-name-note">${t("guest.localNote")}</p>
    </div>
    ${permissionPrimerHtml()}`;
}

function welcomeHtml() {
  const isGuest = !!state.auth?.guest;
  const chosenGuestName = isGuest ? guestFirstName() : "";
  if (isGuest && !chosenGuestName && !state.guestNameSkipped) {
    return guestWelcomeHtml();
  }
  const name = isGuest
    ? (chosenGuestName || t("welcome.there"))
    : (
      state.user?.first_name ||
      state.user?.name?.split(" ")[0] ||
      state.persona?.short_name ||
      state.persona?.name?.split(" ")[0] ||
      t("welcome.there")
    );
  const kind = state.backend?.kind;
  const engineNote = kind === "local"
    ? `<span class="welcome-note">${icon("check")} ${t("welcome.ollama")}</span>`
    : kind === "teacher"
      ? `<span class="welcome-note">${icon("check")} ${t("welcome.teacher")}</span>`
      : kind === "api"
        ? `<span class="welcome-note">${icon("check")} ${t("welcome.solizac")}</span>`
        : state.auth?.demo_mode
          ? `<span class="welcome-note">${icon("spark")} ${t("welcome.demo")}</span>`
          : `<span class="welcome-note">${icon("spark")} ${t("welcome.limited")}</span>`;
  const intro = state.auth?.demo_mode ? t("welcome.introDemo") : t("welcome.intro");
  const ask = `<p class="welcome-ask">${t("welcome.ask")}</p>`;
  const guestNameAction = isGuest
    ? `<button class="guest-name-change" type="button" data-guest-name>${
        chosenGuestName ? t("guest.change") : t("guest.addName")
      }</button>`
    : "";
  return `
    <div class="welcome">
      <p class="welcome-eyebrow">${t("welcome.eyebrow")}</p>
      <h1>${t("welcome.hi", { name: esc(name) })}</h1>
      ${ask}
      <p>${intro}</p>
      ${engineNote}
      ${guestNameAction}
    </div>
    ${permissionPrimerHtml()}`;
}

function avatarHtml() {
  return `<div class="avatar" aria-hidden="true">S</div>`;
}

function draftsHtml(drafts, messageId) {
  return `<div class="drafts">${drafts.map((draft, index) => `
    <div class="draft-card">
      <div class="draft-tone">${esc(draft.tone)}</div>
      <p>${esc(draft.text)}</p>
      <button class="draft-use" data-draft-msg="${esc(messageId)}" data-draft-index="${index}">
        ${t("draft.use")}
      </button>
    </div>`).join("")}</div>`;
}

function readPreviewHtml(preview) {
  if (!preview) return "";
  const from = preview.from
    ? t("draft.replyingTo", { from: esc(preview.from) })
    : t("draft.answering");
  return `<div class="read-preview"><strong>${from}</strong><p>${esc(preview.text)}</p></div>`;
}

function safeSourceUrl(value) {
  try {
    const url = new URL(String(value || ""));
    if (url.protocol !== "https:" && url.protocol !== "http:") return "";
    return url.href;
  } catch (_) {
    return "";
  }
}

function sourcesHtml(sources) {
  if (!Array.isArray(sources) || !sources.length) return "";
  const cards = sources.map((source) => {
    const url = safeSourceUrl(source?.url);
    const body = url
      ? `<a class="source-card" href="${esc(url)}" target="_blank" rel="noopener noreferrer">
           ${icon("globe")}
           <span class="source-copy"><strong>${esc(source.title)}</strong><em>${esc(source.site)}${source.cached ? " · " + t("source.savedCopy") : ""}</em></span>
         </a>`
      : `<div class="source-card">
           ${icon("globe")}
           <span class="source-copy"><strong>${esc(source.title)}</strong><em>${esc(source.site)}</em></span>
         </div>`;
    return `<div class="source-row">${body}</div>`;
  }).join("");
  return `<div class="sources">${cards}</div>`;
}

function permissionStatusHtml(permission) {
  const when = fmtTime(permission.decided_at);
  if (permission.status === "denied") {
    return `<div class="perm-status no">${icon("x")} ${t("perm.denied")}</div>`;
  }
  if (permission.status === "approved") {
    const label = permission.decision === "session" ? t("perm.allowedSession") : t("perm.allowedOnce");
    return `
      <div class="perm-status ok">${icon("check")} ${label}${when ? " · " + when : ""}</div>
      <button class="small-btn" data-manage-access>${icon("shield")} ${t("perm.manage")}</button>`;
  }
  return "";
}

function permissionCardHtml(permission) {
  const pending = permission.status === "pending";
  const scopes = (permission.scopes || []).map((scope) => `
    <li class="scope-item">
      ${icon(scope.icon || "shield")}
      <div class="scope-copy">
        <strong>${esc(scope.label)}</strong>
        <span>${esc(scope.description)}</span>
      </div>
    </li>`).join("");

  const preview = permission.preview
    ? permission.preview.kind === "web"
      ? `<div class="perm-preview"><strong>${t("perm.publicQuestion")}</strong>${esc(permission.preview.query)}<br><em>${t("perm.wikipediaOnly")}</em></div>`
      : `<div class="perm-preview"><strong>${t("perm.messagePreview")}</strong>
        ${t("perm.to", { to: esc(permission.preview.to) })}<br>${esc(permission.preview.body)}
      </div>`
    : "";

  const foot = (permission.scopes || []).some((scope) => scope.id === "web.read")
    ? `<p class="perm-foot">${icon("globe", "icon icon-sm")} ${t("perm.webFoot")}</p>`
    : `<p class="perm-foot">${icon("lock", "icon icon-sm")} ${t("perm.localFoot")}</p>`;

  const actions = pending
    ? `<div class="perm-actions">
        <button class="btn primary" data-decision="once">${t("perm.once")}</button>
        <button class="btn secondary" data-decision="session">${t("perm.session")}</button>
        <button class="btn ghost" data-decision="deny">${t("perm.no")}</button>
      </div>`
    : permissionStatusHtml(permission);

  const title = pending
    ? t("perm.needed")
    : permission.status === "approved" ? t("perm.approved") : t("perm.declined");

  return `
    <div class="perm-card" data-request-id="${esc(permission.id)}">
      <div class="perm-head">
        <div class="perm-icon">${icon("shield")}</div>
        <div>
          <p class="perm-kicker">${t("perm.consent")}</p>
          <h3 class="perm-title">${title}</h3>
        </div>
      </div>
      <p class="perm-reason">${esc(permission.reason)}</p>
      <ul class="scope-list">${scopes}</ul>
      ${preview}
      ${actions}
      ${foot}
    </div>`;
}

function attachmentCardHtml(attachment, deletable = true) {
  if (!attachment) return "";
  const status = attachment.status === "deleted" ? ` · ${t("attach.deleted")}` : "";
  const deletableButton = deletable && attachment.status !== "deleted"
    ? `<button class="small-btn attach-delete" data-delete-attachment="${esc(attachment.id)}">${icon("trash")} ${t("attach.delete")}</button>`
    : "";
  return `
    <div class="msg-attach" data-attachment-id="${esc(attachment.id)}">
      <span class="attach-icon"><svg class="icon"><use href="#i-file"></use></svg></span>
      <span class="attach-copy">
        <strong>${esc(attachment.name)}</strong>
        <em>${esc(attachment.kind || t("attach.document"))} · ${(Number(attachment.size_bytes || 0) / 1024).toFixed(1)} KB · ~${Number(attachment.chars || 0).toLocaleString(uiLocale())} ${t("attach.chars")}${status}</em>
      </span>
      ${deletableButton}
    </div>`;
}

function messageHtml(message) {
  const meta = message.meta || {};
  if (message.kind === "permission") {
    const permission = meta.permission;
    return `
      <div class="msg-row assistant">
        ${avatarHtml()}
        <div class="perm-wrap">
          ${permission ? permissionCardHtml(permission) : `<div class="bubble">${esc(message.content)}</div>`}
          <span class="msg-time">${fmtTime(message.created_at)}</span>
        </div>
      </div>`;
  }

  let inner = `<div class="bubble">${esc(message.content)}</div>`;
  if (meta.attachment) inner += attachmentCardHtml(meta.attachment, message.kind === "answer");
  if (message.image_b64) {
    inner += `
      <div class="answer-image">
        <img src="data:${String(message.image_mime || "image/png")};base64,${message.image_b64}"
             alt="${esc(message.meta?.attachment?.name || t("msg.attachedImage"))}"
             loading="lazy" />
      </div>`;
  }
  if (meta.message_preview) inner += readPreviewHtml(meta.message_preview);
  if (Array.isArray(meta.sources) && meta.sources.length) inner += sourcesHtml(meta.sources);
  if (Array.isArray(meta.drafts) && meta.drafts.length) {
    inner += draftsHtml(meta.drafts, message.id);
  }

  return `
    <div class="msg-row ${message.role}">
      ${message.role === "assistant" ? avatarHtml() : ""}
      <div class="bubble-wrap">
        ${inner}
        <span class="msg-time">${fmtTime(message.created_at)}</span>
      </div>
    </div>`;
}

function renderChat() {
  if (!state.messages.length) {
    chat.innerHTML = welcomeHtml();
  } else {
    chat.innerHTML = state.messages.map(messageHtml).join("");
  }
  const pending = state.messages.some(
    (message) => message.kind === "permission" && message.meta?.permission?.status === "pending"
  );
  scenarioStrip.hidden = pending || !state.scenarios.length;
  scrollToBottom();
}

function appendMessage(message) {
  if (!message) return;
  if (message.id && state.messages.some((item) => item.id === message.id)) return;
  state.messages.push(message);
  renderChat();
}

function showTyping() {
  chat.insertAdjacentHTML(
    "beforeend",
    `<div class="msg-row assistant typing" id="typingRow">
      ${avatarHtml()}
      <div class="bubble"><span></span><span></span><span></span></div>
    </div>`
  );
  scrollToBottom();
}

function removeTyping() {
  const typing = $("#typingRow");
  if (typing) typing.remove();
}

function renderScenarios() {
  scenariosEl.innerHTML = state.scenarios.map((scenario) => `
    <button class="chip" data-prompt="${esc(scenario.prompt)}" ${state.busy ? "disabled" : ""}>
      ${icon(scenario.icon || "spark")} ${esc(scenario.label)}
    </button>`).join("");
}

async function refreshScenarioLabels() {
  // Scenario labels come from the server so they match the planner's language.
  // Only the chips are replaced; messages and an attachment in progress stay.
  const language = state.language;
  try {
    const data = await api(`/api/bootstrap?${qs({
      session_id: state.sessionId,
      language,
    })}`);
    if (language !== state.language) return;
    state.scenarios = data.scenarios || [];
    renderScenarios();
  } catch (_) {
    // Offline or signed out: keep the chips already on screen.
  }
}

function updateEngine() {
  const backend = state.backend || {};
  const live = !!backend.live;
  const degraded = live && backend.online === false;
  const fallback = !!backend.fallback;
  engineDot.classList.toggle("live", live && !degraded);
  engineLabel.textContent = live
    ? (degraded ? t("engine.degraded") : (backend.label || t("engine.model")))
    : (fallback ? t("engine.fallback") : t("engine.demo"));
  engineBadge.title = degraded
    ? t("engine.degradedDetail")
    : (backend.detail || t("engine.status"));
}

function updateLanguageUi({ refreshScenarios = false } = {}) {
  langLabel.textContent = LANG_LABELS[state.language] || "EN";
  input.placeholder = LANG_PLACEHOLDERS[state.language] || LANG_PLACEHOLDERS.en;
  $$("button[data-lang]").forEach((button) => {
    button.classList.toggle("active", button.dataset.lang === state.language);
  });
  document.documentElement.lang =
    state.language === "lg" ? "lg"
      : state.language === "sw" ? "sw"
        : state.language === "fr" ? "fr"
          : "en";
  document.title = t("app.title");
  // Static copy, the sign-in scene and the resend countdown all need the new
  // language immediately; they are not re-rendered by the chat loop.
  applyStaticText();
  updateThemeControl();
  updateEngine();
  // The chat, scenario strip and open sheets contain rendered copy, not
  // data-i18n nodes, so a language switch has to paint them again.
  if (state.user) {
    renderScenarios();
    renderChat();
    if (trustSheet?.classList.contains("open")) renderTrust();
    if (deviceSheet?.classList.contains("open")) renderDevice();
    if (refreshScenarios) refreshScenarioLabels();
  }
  if (state.authView) authScene(state.authView.view, state.authView.data);
  if (codeResendBtn && state.resendLeft > 0) {
    codeResendBtn.textContent = t("auth.resendIn", { left: state.resendLeft });
  }
}

function setBusy(busy) {
  state.busy = busy;
  sendBtn.disabled = busy;
  input.disabled = busy;
  $$(".chip", scenariosEl).forEach((chip) => { chip.disabled = busy; });
}

/* ---------------------------------------------------------- attachments */

function isCloudBackend() {
  return !!state.backend?.cloud;
}

function attachmentConsentRequired() {
  const cloud = isCloudBackend();
  const enabled = cloud ? !!attachConsent?.checked : true;
  if (cloud && !enabled) return true;
  return false;
}

function clearAttachmentUI() {
  state.file = null;
  state.attachmentId = null;
  state.attachmentMeta = null;
  if (attachTray) attachTray.hidden = true;
  if (attachConsentRow) attachConsentRow.hidden = true;
  if (attachConsent) attachConsent.checked = false;
  if (attachName) attachName.textContent = t("attach.document");
  if (attachMeta) attachMeta.textContent = t("attach.metaDefault");
  if (attachIconUse) attachIconUse.setAttribute("href", "#i-file");
  if (fileInput) fileInput.value = "";
}

function renderAttachmentTray() {
  const att = state.attachmentMeta;
  const file = state.file;
  if (!file) {
    clearAttachmentUI();
    return;
  }
  if (attachTray) attachTray.hidden = false;
  const name = att?.name || file.name || t("attach.document");
  const sizeBytes = att?.size_bytes ?? file.size ?? 0;
  const kind = att?.kind || "document";
  const kindLabel =
    kind === "audio" ? t("attach.voiceNote")
      : kind === "image" ? t("attach.image")
        : t("attach.document");
  const chars = att?.chars ?? 0;
  if (attachName) attachName.textContent = name;
  if (attachIconUse) {
    attachIconUse.setAttribute("href", kind === "audio" ? "#i-mic" : "#i-file");
  }
  const limit = state.attachments?.max_bytes_label || "10 MB";
  if (attachMeta) {
    const charText = kind === "document"
      ? ` · ~${Number(chars).toLocaleString(uiLocale())} ${t("attach.chars")}`
      : "";
    attachMeta.textContent = `${kindLabel} · ${(Number(sizeBytes) / 1024).toFixed(1)} KB${charText} · ${t("attach.limit", { limit })} · ${t("attach.deletedAfter", { minutes: state.attachments?.ttl_minutes || 60 })}`;
  }
  if (attachConsentRow) {
    attachConsentRow.hidden = !(isCloudBackend() && state.backend?.label);
    if (attachConsentText) {
      const provider = callProviderLabel();
      if (kind === "audio") {
        attachConsentText.textContent = t("attach.consentAudio", { provider });
      } else if (kind === "image") {
        attachConsentText.textContent = t("attach.consentImage", { provider });
      } else {
        attachConsentText.textContent = t("attach.consentDoc", { provider });
      }
    }
  }
  if (attachConsent) attachConsent.checked = false;
}

async function uploadAttachment(file) {
  const response = await fetch(
    `/api/attachments?${qs({ session_id: state.sessionId, filename: file.name, language: state.language })}`,
    {
      method: "POST",
      headers: { "Content-Type": file.type || "application/octet-stream" },
      body: file,
    }
  );
  if (!response.ok) {
    let detail = t("attach.uploadFailed", { status: response.status });
    try {
      const payload = await response.json();
      if (payload && payload.detail) detail = payload.detail;
    } catch (_) { /* keep default */ }
    throw new Error(detail);
  }
  const payload = await response.json();
  if (payload.session_id) state.sessionId = payload.session_id;
  state.attachmentId = payload.attachment?.id || null;
  state.attachmentMeta = payload.attachment || null;
  state.file = file;
  renderAttachmentTray();
  return payload.attachment;
}

async function finishVoiceRecording(prefix = "voice-note") {
  const blob = await stopRecording();
  const wav = await blobToWav(blob);
  return voiceNoteFile(wav, prefix);
}

async function toggleMic() {
  if (state.busy || state.callMode === "solizac") return;
  if (state.recording) {
    if (micBtn) micBtn.disabled = true;
    try {
      const file = await finishVoiceRecording();
      state.file = file;
      state.attachmentId = null;
      state.attachmentMeta = {
        name: file.name,
        kind: "audio",
        size_bytes: file.size,
        chars: 0,
        status: "ready",
      };
      renderAttachmentTray();
      toast(t("toast.voiceReady"));
    } catch (error) {
      toast(error.message || t("toast.voiceSaveError"));
    } finally {
      if (micBtn) micBtn.disabled = false;
    }
    return;
  }
  clearAttachmentUI();
  try {
    await startRecording();
    if (micBtn) micBtn.classList.add("recording");
    toast(t("toast.recording"));
  } catch (error) {
    const message = error.message || t("mic.recordNeeded");
    toast(message);
    showMicBanner(message);
  }
}


/* -------------------------------------------------------------- accounts */

/*
 * The sign-in card mirrors the server handshake: email -> code -> name.
 * The browser only remembers the pending address and the short-lived
 * registration token in memory. It never sets a verified flag, user id or
 * cookie itself; those come back from the server after the code matches.
 */

const AUTH_ERRORS = {
  google_not_configured: "auth.googleNotConfigured",
  google_cancelled: "auth.googleCancelled",
  google_state: "auth.googleState",
  google_failed: "auth.googleFailed",
  google_unavailable: "auth.googleUnavailable",
  rate_limited: "auth.rateLimited",
};

function showAuthError(code) {
  const key = AUTH_ERRORS[code];
  if (!key) {
    authError.hidden = true;
    return;
  }
  authError.textContent = t(key);
  authError.hidden = false;
}

function setAuthErrorText(message) {
  authError.textContent = message || t("auth.error");
  authError.hidden = false;
}

function clearAuthError() {
  authError.textContent = "";
  authError.hidden = true;
}

async function postAuth(path, body) {
  const response = await fetch(path, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    let detail = payload.detail;
    if (Array.isArray(detail)) {
      detail = detail.map((item) => item.msg || t("auth.invalidValue")).join(" ");
    }
    const error = new Error(detail || t("auth.requestFailed", { status: response.status }));
    error.status = response.status;
    throw error;
  }
  return payload;
}

async function authStatus() {
  const response = await fetch("/api/auth/status", {
    headers: { Accept: "application/json" },
  });
  if (!response.ok) throw new Error(t("auth.checkFailed", { status: response.status }));
  return response.json();
}

function authScene(view, data = {}) {
  // Keep the scene copy in one place so it can be re-rendered when the user
  // switches language while the sign-in card is open. Views mirror the server
  // handshake step, not the form visibility.
  state.authView = { view, data };
  if (view === "checking") {
    authBubble.textContent = t("auth.checking");
    authSub.textContent = t("auth.oneMoment");
    return;
  }
  if (view === "down") {
    authBubble.textContent = t("auth.unavailable");
    authSub.textContent = t("auth.serverDown");
    return;
  }
  if (view === "notReady") {
    authBubble.textContent = t("auth.notReady");
    authSub.textContent = t("auth.notReadySub");
    return;
  }
  if (view === "noEmail") {
    authBubble.textContent = t("auth.welcome");
    authSub.textContent = t("auth.emailMissing");
    return;
  }
  if (view === "demoOnly") {
    authBubble.textContent = t("auth.welcome");
    authSub.textContent = t("auth.demoOnlySub");
    return;
  }
  if (view === "code") {
    authBubble.textContent = t("auth.checkInbox");
    authSub.textContent = t("auth.codeExpires", {
      target: data.target || "",
      minutes: data.minutes || 10,
    });
    return;
  }
  if (view === "name") {
    authBubble.textContent = t("auth.oneLast");
    authSub.textContent = t("auth.emailVerified");
    return;
  }
  if (view === "google") {
    authBubble.textContent = t("auth.openingGoogle");
    authSub.textContent = t("auth.chooseAccount");
    return;
  }
  // "gate": email is the primary method, alternatives are rendered separately.
  authBubble.textContent = t("auth.welcome");
  authSub.textContent = data.emailReady ? t("auth.subEmail") : t("auth.useMethod");
}

function authStep(step) {
  // One visible panel at a time. "email" may legitimately show no form when
  // SMTP is missing; renderAuthGate explains that and offers Google/dev/demo.
  emailForm.hidden = step !== "email" || !state.authStatus?.email_code;
  codeForm.hidden = step !== "code";
  nameForm.hidden = step !== "name";
  const alternatives = !!(
    state.authStatus?.google ||
    state.authStatus?.dev_login ||
    state.authStatus?.demo_access
  );
  if (authDivider) {
    authDivider.hidden = step !== "email" || !state.authStatus?.email_code;
  }
  authAlt.hidden = step !== "email" || !alternatives;
  clearAuthError();
}

function stopResendCountdown() {
  if (state.resendTimer) {
    clearInterval(state.resendTimer);
    state.resendTimer = null;
  }
  state.resendLeft = 0;
  if (codeResendBtn) {
    codeResendBtn.disabled = false;
    codeResendBtn.textContent = t("auth.resend");
  }
}

function resetAuthFlow({ focus = true } = {}) {
  state.pendingEmail = null;
  state.registrationToken = null;
  stopResendCountdown();
  if (codeInput) codeInput.value = "";
  if (codeHint) {
    codeHint.textContent = "";
    codeHint.hidden = true;
  }
  if (nameInput) nameInput.value = "";
  authStep("email");
  if (focus && emailInput) emailInput.focus();
}

function renderAuthGate(status) {
  state.authStatus = status;
  document.body.classList.remove("authed");
  authGate.hidden = false;
  authActions.hidden = false;
  authFine.hidden = false;
  googleSignIn.hidden = !status.google;
  devSignIn.hidden = !status.dev_login;
  demoSignIn.hidden = !status.demo_access;
  authDemoNote.hidden = !status.demo_access;
  signOutBtn.hidden = true;
  resetAuthFlow({ focus: false });

  const emailReady = !!status.email_code;
  const anyMethod =
    emailReady || status.google || status.dev_login || status.demo_access;
  authActions.hidden = !anyMethod;
  authFine.hidden = !anyMethod;

  if (!anyMethod) {
    authScene("notReady");
    setAuthErrorText(t("auth.notConfigured"));
  } else if (!emailReady) {
    authScene(status.demo_access ? "demoOnly" : "noEmail");
  } else {
    authScene("gate", { emailReady });
  }
}

async function refreshAuthGate() {
  try {
    renderAuthGate(await authStatus());
  } catch (error) {
    authGate.hidden = false;
    authScene("down");
    authActions.hidden = true;
    authFine.hidden = true;
    setAuthErrorText(error.message);
  }
}

function handleUnauthorized() {
  if (document.body.classList.contains("authed")) {
    refreshAuthGate();
  }
}

function hideAuthGate() {
  authGate.hidden = true;
  clearAuthError();
  document.body.classList.add("authed");
  if (signOutBtn) signOutBtn.hidden = false;
}

function startResendCountdown(seconds) {
  if (!codeResendBtn) return;
  let left = Math.max(0, Math.ceil(Number(seconds) || 0));
  if (state.resendTimer) clearInterval(state.resendTimer);
  state.resendTimer = null;
  state.resendLeft = left;
  codeResendBtn.disabled = left > 0;
  codeResendBtn.textContent =
    left > 0 ? t("auth.resendIn", { left }) : t("auth.resend");
  if (left <= 0) return;
  state.resendTimer = setInterval(() => {
    left -= 1;
    state.resendLeft = left;
    if (left <= 0) {
      clearInterval(state.resendTimer);
      state.resendTimer = null;
      codeResendBtn.disabled = false;
      codeResendBtn.textContent = t("auth.resend");
      return;
    }
    codeResendBtn.textContent = t("auth.resendIn", { left });
  }, 1000);
}

async function requestEmailCode(email) {
  // Step 1. The server throttles by address and returns a masked destination
  // plus a countdown. In local debug mode it also returns the code so the flow
  // can be tested without a mailbox; that field is never present in production.
  emailStartBtn.disabled = true;
  const originalLabel = emailStartBtn.textContent;
  emailStartBtn.textContent = t("auth.sending");
  try {
    const payload = await postAuth("/auth/email/start", { email });
    state.pendingEmail = payload.email || email;
    emailInput.value = state.pendingEmail;
    codeTarget.textContent = payload.masked || state.pendingEmail;
    codeInput.value = "";
    authStep("code");
    const minutes = Math.max(1, Math.round((payload.expires_in || 600) / 60));
    authScene("code", { target: payload.masked || state.pendingEmail, minutes });
    codeHint.textContent = payload.debug_code
      ? t("auth.debugCode", { code: payload.debug_code })
      : "";
    codeHint.hidden = !payload.debug_code;
    startResendCountdown(payload.resend_in ?? 45);
    codeInput.focus();
  } catch (error) {
    setAuthErrorText(error.message);
  } finally {
    emailStartBtn.disabled = false;
    emailStartBtn.textContent = originalLabel;
  }
}

async function startEmailCode(event) {
  event?.preventDefault();
  const email = String(emailInput.value || "").trim();
  if (!email) {
    setAuthErrorText(t("auth.enterEmail"));
    emailInput.focus();
    return;
  }
  await requestEmailCode(email);
}

async function verifyEmailCode(event) {
  // Step 2. A successful response either opens an existing account immediately
  // (the cookie arrives with it) or returns needs_name plus a one-use token.
  // The token, not the typed email, is what authorizes account creation.
  event?.preventDefault();
  const code = String(codeInput.value || "").replace(/\D/g, "").slice(0, 6);
  if (code.length !== 6) {
    setAuthErrorText(t("auth.enterCode"));
    codeInput.focus();
    return;
  }
  if (!state.pendingEmail) {
    resetAuthFlow();
    setAuthErrorText(t("auth.requestNew"));
    return;
  }
  codeVerifyBtn.disabled = true;
  const originalLabel = codeVerifyBtn.textContent;
  codeVerifyBtn.textContent = t("auth.checkingCode");
  try {
    const payload = await postAuth("/auth/email/verify", {
      email: state.pendingEmail,
      code,
    });
    if (payload.authenticated) {
      window.location.reload();
      return;
    }
    if (payload.needs_name) {
      state.registrationToken = payload.registration_token;
      authStep("name");
      authScene("name");
      nameInput.value = payload.suggested_name || "";
      nameInput.focus();
      nameInput.select();
      return;
    }
    setAuthErrorText(t("auth.couldNotFinish"));
  } catch (error) {
    setAuthErrorText(error.message);
  } finally {
    codeVerifyBtn.disabled = false;
    codeVerifyBtn.textContent = originalLabel;
  }
}

async function registerAccount(event) {
  // Step 3. The display name is the only piece of account data the browser
  // supplies. Everything else (email, verified state, user id) comes from the
  // consumed token on the server.
  event?.preventDefault();
  const name = String(nameInput.value || "").trim();
  if (!name) {
    setAuthErrorText(t("auth.tellName"));
    nameInput.focus();
    return;
  }
  if (!state.registrationToken) {
    resetAuthFlow();
    setAuthErrorText(t("auth.expired"));
    return;
  }
  nameSubmitBtn.disabled = true;
  const originalLabel = nameSubmitBtn.textContent;
  nameSubmitBtn.textContent = t("auth.creating");
  try {
    await postAuth("/auth/register", {
      registration_token: state.registrationToken,
      name,
    });
    window.location.reload();
  } catch (error) {
    setAuthErrorText(error.message);
  } finally {
    nameSubmitBtn.disabled = false;
    nameSubmitBtn.textContent = originalLabel;
  }
}

function backToEmail() {
  const previous = state.pendingEmail;
  resetAuthFlow({ focus: false });
  emailInput.value = previous || "";
  authScene("gate", { emailReady: !!state.authStatus?.email_code });
  emailInput.focus();
}

async function signOut() {
  if (signOutBtn) signOutBtn.disabled = true;
  let ok = false;
  try {
    const response = await fetch("/auth/logout", {
      method: "POST",
      headers: { Accept: "application/json" },
    });
    ok = response.ok;
  } catch (_) { /* reported below */ }
  if (!ok) {
    if (signOutBtn) signOutBtn.disabled = false;
    toast(t("auth.couldNotSignOut"));
    return;
  }
  localStorage.removeItem("solizac.session");
  window.location.href = "/";
}

async function devSignInNow() {
  if (devSignIn) devSignIn.disabled = true;
  try {
    const response = await fetch("/auth/dev", {
      method: "POST",
      headers: { Accept: "application/json" },
    });
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}));
      throw new Error(payload.detail || t("auth.signInFailed", { status: response.status }));
    }
    window.location.reload();
  } catch (error) {
    setAuthErrorText(error.message);
  } finally {
    if (devSignIn) devSignIn.disabled = false;
  }
}

async function demoSignInNow() {
  if (demoSignIn) demoSignIn.disabled = true;
  try {
    const response = await fetch("/auth/demo", {
      method: "POST",
      headers: { Accept: "application/json" },
    });
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}));
      throw new Error(payload.detail || t("auth.signInFailed", { status: response.status }));
    }
    window.location.reload();
  } catch (error) {
    setAuthErrorText(error.message);
  } finally {
    if (demoSignIn) demoSignIn.disabled = false;
  }
}

/* ------------------------------------------------------------ bootstrap */

function applyBootstrap(data) {
  state.sessionId = data.session?.id || state.sessionId;
  if (state.sessionId) localStorage.setItem("solizac.session", state.sessionId);
  state.language = data.session?.language || state.language;
  localStorage.setItem("solizac.lang", state.language);
  state.messages = data.messages || [];
  state.memories = data.memories || [];
  state.device = data.device || null;
  state.scenarios = data.scenarios || [];
  state.backend = data.backend || null;
  state.attachments = data.attachments || null;
  state.persona = data.persona || null;
  state.user = data.user || null;
  state.auth = data.auth || null;
  applyGuestName();
  state.grants = data.grants || [];
  clearAttachmentUI();

  updatePersonaLabel();
  updateLanguageUi();
  updateEngine();
  renderScenarios();
  renderChat();
  renderAttachmentTray();
  refreshMicPermission();
}

async function init() {
  bindEvents();
  applyStaticText();
  // The head script selects the theme before paint; this syncs the control's
  // translated label and the mobile browser theme colour with that choice.
  applyTheme(document.documentElement.dataset.theme || "dark");
  authScene("checking");
  chat.innerHTML = `<div class="empty">Waking up…</div>`;

  const params = new URLSearchParams(window.location.search);
  const authErrorCode = params.get("auth_error");
  if (authErrorCode) {
    history.replaceState({}, "", window.location.pathname);
  }

  let status;
  try {
    status = await authStatus();
  } catch (error) {
    authGate.hidden = false;
    authScene("down");
    authActions.hidden = true;
    authFine.hidden = true;
    setAuthErrorText(error.message);
    return;
  }

  if (!status.authenticated) {
    renderAuthGate(status);
    if (authErrorCode) showAuthError(authErrorCode);
    return;
  }

  try {
    const data = await api(`/api/bootstrap?${qs({
      session_id: state.sessionId,
      language: state.language,
    })}`);
    applyBootstrap(data);
    hideAuthGate();
    if (authErrorCode) showAuthError(authErrorCode);
  } catch (error) {
    if (error.status === 401) {
      await refreshAuthGate();
      if (authErrorCode) showAuthError(authErrorCode);
      return;
    }
    authGate.hidden = true;
    document.body.classList.add("authed");
    chat.innerHTML = `
      <div class="empty">
        ${icon("alert")}
        I couldn't reach the local server.<br><br>
        ${esc(error.message)}
        <br><br>
        <button class="small-btn" data-retry>Retry</button>
      </div>`;
  }
}

/* ------------------------------------------------------------------ chat */

async function sendMessage(text) {
  const message = String(text || "").trim();
  if (state.busy) return;
  if (!message && !state.file) return;
  if (state.file && attachmentConsentRequired() && !state.callConsentGranted) {
    const audio = state.attachmentMeta?.kind === "audio" || String(state.file.type || "").startsWith("audio/");
    toast(audio ? t("toast.consentAudio") : t("toast.consentDoc"));
    return;
  }
  const consentGranted = state.file
    ? (isCloudBackend() ? (!!attachConsent?.checked || state.callConsentGranted) : true)
    : true;

  setBusy(true);
  input.value = "";
  if (state.file && !state.attachmentId) {
    try {
      const attachment = await uploadAttachment(state.file);
      state.attachmentId = attachment?.id || state.attachmentId;
      state.attachmentMeta = attachment || state.attachmentMeta;
      if (attachment?.session_id) state.sessionId = attachment.session_id;
    } catch (error) {
      setBusy(false);
      toast(error.message);
      return;
    }
  }
  state.messages.push({
    id: `local-${Date.now()}`,
    role: "user",
    content: message || (state.attachmentMeta?.name ? `Analyse ${state.attachmentMeta.name}.` : ""),
    kind: state.file ? "attachment" : "text",
    created_at: new Date().toISOString(),
    meta: state.file ? { attachment: state.attachmentMeta || { id: state.attachmentId, name: state.attachmentMeta?.name, kind: "Document", status: "ready", size_bytes: 0, chars: 0 } } : {},
  });
  renderChat();
  showTyping();

  try {
    const response = await api("/api/chat", {
      method: "POST",
      body: JSON.stringify({
        session_id: state.sessionId,
        message,
        language: state.language,
        attachment_id: state.attachmentId,
        cloud_consent: consentGranted,
      }),
    });
    removeTyping();
    if (response.session_id) {
      state.sessionId = response.session_id;
      localStorage.setItem("solizac.session", state.sessionId);
    }
    if (response.type === "answer") {
      appendMessage(response.message);
      if (response.image_b64) {
        const last = state.messages[state.messages.length - 1];
        if (last) {
          last.image_b64 = response.image_b64;
          last.image_mime = response.image_mime;
          renderChat();
        }
      }
      await runUiActions(response.ui);
      const sourceKind =
        state.messages
          .filter((message) => message.role === "user")
          .pop()?.meta?.attachment?.kind;
      const isCall =
        Array.isArray(response.ui) &&
        response.ui.some((item) => item && item.type === "call");
      const inVoiceCall = state.callMode === "solizac" && state.inCall;
      if (response.reply && (sourceKind === "audio" || isCall)) {
        // Audio-transcribed answers and live-call lines are spoken back through
        // text-to-speech; plain text chat answers stay text-only.
        if (inVoiceCall) {
          if (callTranscript) {
            callTranscript.hidden = false;
            callTranscript.textContent = response.reply;
          }
          setCallStatus(t("call.speaking"));
          speak(response.reply, state.language, () => {
            if (state.callMode === "solizac") setCallStatus(t("call.tapMic"));
          });
        } else {
          speak(response.reply, state.language);
        }
      }
      if (response.drafts?.length) {
        toast(t("toast.repliesReady"));
      }
      clearAttachmentUI();
      renderChat();
    } else if (response.type === "attachment_consent_required") {
      toast(t("toast.consentTo", { provider: response.consent?.provider_label || t("call.providerTeacher") }));
      return;
    } else if (response.type === "permission_required") {
      appendMessage(response.message);
    } else if (response.type === "error") {
      toast(response.error || t("toast.somethingWrong"));
    }
  } catch (error) {
    removeTyping();
    toast(error.message);
  } finally {
    setBusy(false);
    if (!state.callMode) input.focus();
  }
}

async function deleteAttachmentNow(button) {
  const card = button.closest(".msg-attach");
  const id = card?.dataset.attachmentId;
  if (!id) return;
  try {
    await api(`/api/attachments/${id}?session_id=${encodeURIComponent(state.sessionId)}`, { method: "DELETE" });
  } catch (error) {
    toast(error.message);
    return;
  }
  if (state.attachmentId === id) clearAttachmentUI();
  state.messages = state.messages.map((message) => {
    if (!message.meta?.attachment || message.meta.attachment.id !== id) return message;
    const next = { ...message, meta: { ...message.meta, attachment: { ...message.meta.attachment, status: "deleted" } } };
    return next;
  });
  renderChat();
}

async function decidePermission(requestId, decision, button) {
  const card = button.closest(".perm-card");
  if (card) {
    $$("button", card).forEach((item) => { item.disabled = true; });
  }
  try {
    const response = await api(`/api/permissions/${requestId}/decision`, {
      method: "POST",
      body: JSON.stringify({ session_id: state.sessionId, decision }),
    });
    if (response.session_id) state.sessionId = response.session_id;

    const permissionMessage = state.messages.find(
      (message) => message.kind === "permission" && message.meta?.request_id === requestId
    );
    if (permissionMessage) {
      try {
        permissionMessage.meta.permission = await api(
          `/api/permissions/${requestId}?${qs({ session_id: state.sessionId })}`
        );
      } catch (_) { /* keep the local state */ }
    }

    if (response.type === "answer") {
      appendMessage(response.message);
      await runUiActions(response.ui);
      toast(decision === "deny" ? t("toast.nothingAccessed") : t("toast.approved"));
    } else if (response.type === "permission_required") {
      appendMessage(response.message);
    }
    renderChat();
    await refreshGrants();
  } catch (error) {
    toast(error.message);
    if (card) $$("button", card).forEach((item) => { item.disabled = false; });
  }
}

async function useDraft(button) {
  const messageId = button.dataset.draftMsg;
  const index = Number(button.dataset.draftIndex);
  const message = state.messages.find((item) => String(item.id) === String(messageId));
  const draft = message?.meta?.drafts?.[index];
  const recipient = message?.meta?.message_preview?.from;
  const channel = message?.meta?.message_preview?.channel || "sms";
  if (!draft) return;
  if (!recipient) {
    toast(t("toast.recipientFirst"));
    return;
  }
  button.disabled = true;
  try {
    const response = await api("/api/actions", {
      method: "POST",
      body: JSON.stringify({
        session_id: state.sessionId,
        action: "messages.send",
        args: { name: recipient, body: draft.text, channel },
        language: state.language,
      }),
    });
    if (response.session_id) state.sessionId = response.session_id;
    if (response.type === "permission_required") {
      appendMessage(response.message);
    } else if (response.type === "answer") {
      appendMessage(response.message);
      await runUiActions(response.ui);
      toast(t("toast.sentTo", { name: recipient }));
    }
  } catch (error) {
    button.disabled = false;
    toast(error.message);
  }
}

async function runUiActions(actions) {
  if (!Array.isArray(actions)) return;
  for (const action of actions) {
    if (action.type === "open_device") {
      await openDevice(action.tab || "inbox");
    } else if (action.type === "device_refresh") {
      if (action.tab) {
        state.deviceTab = action.tab;
        syncDeviceTabs();
      }
      await refreshDevice();
      if (deviceSheet.classList.contains("open")) renderDevice();
    } else if (action.type === "call") {
      openCall(action);
    } else if (action.type === "whatsapp") {
      // Backend name is kept for compatibility; the UI presents a neutral
      // message-draft panel rather than a phone-app screen.
      openMessageDraft(action);
    } else if (action.type === "memory_refresh") {
      await refreshMemories();
      if (trustSheet.classList.contains("open")) renderTrust();
    }
  }
}

/* --------------------------------------------------------------- sidebar */

// On wide screens the sidebar is a static column. Below 900px it becomes an
// off-canvas drawer: the menu button opens it, the backdrop or Escape closes
// it, and inert keeps the hidden links out of the keyboard tab order.
function sidebarDrawerMode() {
  return sidebarMedia.matches;
}

function syncSidebarA11y() {
  if (sidebarDrawerMode()) {
    sidebar.setAttribute("role", "dialog");
    sidebar.setAttribute("aria-modal", "true");
    if (!sidebar.classList.contains("open")) {
      sidebar.setAttribute("aria-hidden", "true");
      sidebar.inert = true;
    }
  } else {
    sidebar.removeAttribute("role");
    sidebar.removeAttribute("aria-modal");
    sidebar.removeAttribute("aria-hidden");
    sidebar.inert = false;
  }
}

function openSidebar() {
  if (!sidebarDrawerMode()) return;
  sidebar.classList.add("open");
  sidebar.inert = false;
  sidebar.removeAttribute("aria-hidden");
  sidebarBackdrop.hidden = false;
  requestAnimationFrame(() => sidebarBackdrop.classList.add("open"));
  menuBtn.setAttribute("aria-expanded", "true");
  setTimeout(() => sidebarCloseBtn?.focus(), 60);
}

function closeSidebar({ restoreFocus = true } = {}) {
  const wasOpen = sidebar.classList.contains("open");
  sidebar.classList.remove("open");
  sidebarBackdrop.classList.remove("open");
  menuBtn.setAttribute("aria-expanded", "false");
  if (sidebarDrawerMode()) {
    sidebar.setAttribute("aria-hidden", "true");
    sidebar.inert = true;
  }
  if (wasOpen) {
    setTimeout(() => {
      if (!sidebar.classList.contains("open")) sidebarBackdrop.hidden = true;
    }, 260);
  } else {
    sidebarBackdrop.hidden = true;
  }
  if (wasOpen && restoreFocus && sidebarDrawerMode()) menuBtn.focus();
}

function toggleSidebar() {
  if (sidebar.classList.contains("open")) closeSidebar();
  else openSidebar();
}

function onSidebarModeChange() {
  closeSidebar({ restoreFocus: false });
  syncSidebarA11y();
}

/* ---------------------------------------------------------------- sheets */

function openSheet(id) {
  // A sheet and the drawer both use the viewport; keep them from stacking.
  closeSidebar({ restoreFocus: false });
  closeSheets();
  langMenu.hidden = true;
  const sheet = document.getElementById(id);
  if (!sheet) return;
  sheet.classList.add("open");
  sheet.setAttribute("aria-hidden", "false");
  const closeButton = sheet.querySelector(".sheet-close");
  if (closeButton) setTimeout(() => closeButton.focus(), 50);
}

function closeSheets() {
  $$(".sheet.open").forEach((sheet) => {
    sheet.classList.remove("open");
    sheet.setAttribute("aria-hidden", "true");
  });
}

function syncTrustTabs() {
  $$("[data-trust-tab]").forEach((tab) => {
    tab.classList.toggle("active", tab.dataset.trustTab === state.trustTab);
  });
}

function syncDeviceTabs() {
  $$("[data-device-tab]").forEach((tab) => {
    tab.classList.toggle("active", tab.dataset.deviceTab === state.deviceTab);
  });
}

async function openTrust(tab = "audit") {
  state.trustTab = tab;
  syncTrustTabs();
  openSheet("trustSheet");
  trustBody.innerHTML = `<div class="empty">Reading the local audit log…</div>`;
  await Promise.all([refreshAudit(), refreshGrants(), refreshMemories()]);
  await refreshMicPermission();
  renderTrust();
}

async function refreshAudit() {
  try {
    const data = await api(`/api/audit?${qs({ session_id: state.sessionId, limit: 120 })}`);
    state.audit = data.events || [];
  } catch (_) {
    state.audit = [];
  }
}

async function refreshGrants() {
  try {
    const data = await api(`/api/grants?${qs({ session_id: state.sessionId })}`);
    state.grants = data.grants || [];
  } catch (_) {
    state.grants = [];
  }
}

async function refreshMemories() {
  try {
    const data = await api(`/api/memories?${qs({ session_id: state.sessionId })}`);
    state.memories = data.memories || [];
  } catch (_) {
    state.memories = [];
  }
}

async function refreshDevice() {
  try {
    state.device = await api("/api/device");
  } catch (_) { /* keep existing */ }
}

function renderTrust() {
  let content;
  if (state.trustTab === "audit") content = auditHtml();
  else if (state.trustTab === "access") content = accessHtml();
  else if (state.trustTab === "memory") content = memoryHtml();
  else content = accountHtml();
  trustBody.innerHTML = content + creditHtml();
}

function creditHtml() {
  return `
    <div class="trust-credit">
      <span>${t("credit.line")}</span>
      <span class="trust-credit-links">
        <a href="/privacy" target="_blank" rel="noopener">${t("credit.privacy")}</a>
        <span aria-hidden="true">·</span>
        <a href="/terms" target="_blank" rel="noopener">${t("credit.terms")}</a>
      </span>
    </div>`;
}

function accountHtml() {
  const user = state.user || {};
  const name = user.name || user.email || "";
  const email = user.email || "";
  const signedIn = [name, email && email !== name ? `(${email})` : ""]
    .filter(Boolean)
    .join(" ");
  const word = t("account.deleteConfirmWord");
  return `
    <div class="trust-footer account-summary">
      <p><strong>${esc(signedIn)}</strong></p>
      <p>${t("account.exportBody")}</p>
      <a class="small-btn" href="/api/account/export">${icon("download")} ${t("account.export")}</a>
    </div>
    <div class="trust-footer">
      <p class="account-danger-title">${t("account.deleteKicker")}</p>
      <p>${t("account.deleteBody")}</p>
      <p>${t("account.retention")}</p>
      <label class="account-delete-label" for="accountDeleteConfirm">${t("account.deleteConfirmLabel", { word: esc(word) })}</label>
      <input class="account-delete-input" id="accountDeleteConfirm" autocomplete="off" spellcheck="false" placeholder="${esc(word)}">
      <button class="small-btn danger" type="button" data-delete-account disabled>${icon("trash")} ${t("account.delete")}</button>
    </div>`;
}

function auditHtml() {
  const exportHref = `/api/audit/export?${qs({ session_id: state.sessionId })}`;
  const toolbar = `
    <div class="audit-toolbar">
      <p>${t("trust.auditToolbar")}</p>
      <a class="small-btn" href="${exportHref}">${icon("download")} ${t("trust.export")}</a>
    </div>`;

  if (!state.audit.length) {
    return toolbar + `<div class="empty">${icon("list")}${t("trust.noActivity")}</div>`;
  }

  const rows = state.audit.map((event) => {
    const label = t(AUDIT_LABELS[event.event]) || event.event.replaceAll(".", " ");
    const scopes = event.detail?.scopes || (event.scope ? [event.scope] : []);
    const chips = scopes.map((scope) => `<span class="audit-scope">${esc(scope)}</span>`).join(" ");
    const mode = event.detail?.mode ? t("audit.mode", { mode: esc(event.detail.mode) }) : "";
    const count = event.detail?.count ? t("audit.count", { count: event.detail.count }) : "";
    const error = event.detail?.error ? t("audit.error", { error: esc(event.detail.error) }) : "";
    const meta = [mode, count, error].filter(Boolean).join(" · ");
    const bad = ["denied", "error", "failed"].includes(event.status) || /denied|failed|blocked/.test(event.event);
    const warn = /requested/.test(event.event);
    const dotClass = bad ? "bad" : warn ? "warn" : "";
    return `
      <div class="audit-item">
        <span class="audit-dot ${dotClass}"></span>
        <div>
          <div class="audit-event">${esc(label)}</div>
          ${meta ? `<div class="audit-meta">${meta}</div>` : ""}
          ${chips ? `<div>${chips}</div>` : ""}
        </div>
        <span class="audit-time">${fmtTime(event.created_at)}</span>
      </div>`;
  }).join("");

  return toolbar + `<div class="audit-list">${rows}</div>`;
}

function accessHtml() {
  const mic = state.micPermission || "unknown";
  const micLabel = t(MIC_LABELS[mic] || MIC_LABELS.unknown);
  const micNote = mic === "denied"
    ? t("trust.micNoteDenied")
    : mic === "insecure"
      ? t("trust.micNoteInsecure")
      : mic === "unsupported"
        ? t("trust.micNoteUnsupported")
        : t("trust.micNoteOk");
  const micAction = mic === "granted"
    ? `<span class="perm-ok">${icon("check")} ${t("trust.allowed")}</span>`
    : `<button class="small-btn" type="button" data-mic-permit>${mic === "denied" ? t("trust.checkAgain") : t("primer.allowMic")}</button>`;

  const cards = state.grants.map((grant) => `
    <div class="grant-card">
      <div class="grant-top">
        <span class="grant-name">${esc(grant.label)}</span>
        <span class="grant-mode">${grant.mode === "session" ? t("trust.grantSession") : t("trust.grantOnce")}</span>
      </div>
      <div class="grant-meta">
        ${grant.expires_at ? t("trust.expiresAt", { time: fmtTime(grant.expires_at) }) : t("trust.oneTime")}
      </div>
      <button class="grant-revoke" data-grant-revoke="${esc(grant.id)}">${t("trust.revoke")}</button>
    </div>`).join("");

  const demoReset = state.auth?.demo_mode
    ? `<div class="trust-footer">
        <p>${t("trust.resetBody")}</p>
        <button class="small-btn danger" data-reset-demo>${icon("trash")} ${t("trust.reset")}</button>
      </div>`
    : "";

  return `
    <div class="perm-panel">
      <p class="perm-kicker">${t("trust.browserPerms")}</p>
      <div class="perm-card">
        <div class="perm-top">
          <span class="perm-name">${icon("mic")} ${t("trust.micName")}</span>
          <span class="perm-state ${mic === "granted" ? "ok" : mic === "denied" ? "bad" : ""}">${esc(micLabel)}</span>
        </div>
        <p class="perm-note">${esc(micNote)}</p>
        <div class="perm-action">${micAction}</div>
      </div>
      <div class="perm-card">
        <div class="perm-top">
          <span class="perm-name">${icon("paperclip")} ${t("trust.filesName")}</span>
          <span class="perm-state">${t("trust.filePicker")}</span>
        </div>
        <p class="perm-note">${t("trust.filesNote")}</p>
      </div>
    </div>
    <div class="memory-note">${icon("lock")} ${t("trust.scoped")}</div>
    ${cards || `<div class="empty">${icon("shield")}${t("trust.noAccess")}</div>`}
    ${demoReset}`;
}

function memoryHtml() {
  if (!state.memories.length) {
    return `<div class="empty">${icon("spark")}${t("trust.noMemories")}</div>`;
  }
  const cards = state.memories.map((memory) => {
    const learned = memory.source === "lesson";
    const text = learned
      ? String(memory.text || "").replace(/^\[Rule\]\s*/i, "")
      : memory.text;
    return `
    <div class="memory-card">
      ${learned ? `<span class="memory-tag">${t("memory.rule")}</span>` : ""}
      <p>${esc(text)}</p>
      <button class="memory-del" data-memory-del="${memory.id}" aria-label="${t("memory.deleteAria")}">
        ${icon("trash")}
      </button>
    </div>`;
  }).join("");
  return `
    <div class="memory-note">${icon("lock")} ${t("trust.memoryNote")}</div>
    ${cards}`;
}

async function openDevice(tab = "inbox") {
  state.deviceTab = tab;
  syncDeviceTabs();
  openSheet("deviceSheet");
  deviceBody.innerHTML = `<div class="empty">${t("device.opening")}</div>`;
  await refreshDevice();
  renderDevice();
}

function renderDevice() {
  const device = state.device;
  if (!device) {
    deviceBody.innerHTML = `<div class="empty">${t("device.none")}</div>`;
    return;
  }
  const title = $("#deviceTitle");
  if (title) {
    const name = device.persona?.short_name;
    title.textContent = name ? t("device.workspaceOf", { name }) : t("device.yourWorkspace");
  }
  const banner = `<div class="device-banner">${icon("alert")} ${t("device.demoBanner")}</div>`;

  if (state.deviceTab === "inbox") {
    const items = (device.inbox || []).map((message) => `
      <div class="inbox-item">
        <div class="inbox-avatar ${message.unread ? "unread" : ""}">${initials(message.sender)}</div>
        <div class="inbox-main">
          <div class="inbox-top">
            <span class="inbox-name">${esc(message.sender)}</span>
            <span class="inbox-time">${relDay(message.received_at)}</span>
          </div>
          <p class="inbox-text">${esc(message.body)}</p>
          <div class="inbox-tags">
            ${message.unread ? `<span class="tag unread">${t("device.unread")}</span>` : ""}
            <span class="tag">${esc(message.channel)}</span>
          </div>
        </div>
      </div>`).join("");
    deviceBody.innerHTML = banner + (items || `<div class="empty">${t("device.inboxEmpty")}</div>`);
    return;
  }

  if (state.deviceTab === "sent") {
    const items = (device.outbox || []).map((message) => `
      <div class="inbox-item">
        <div class="inbox-avatar">${initials(message.name)}</div>
        <div class="inbox-main">
          <div class="inbox-top">
            <span class="inbox-name">${t("device.to", { name: esc(message.name) })}</span>
            <span class="inbox-time">${relDay(message.created_at)}</span>
          </div>
          <p class="inbox-text">${esc(message.body)}</p>
          <div class="inbox-tags">
            <span class="tag unread">${t("device.sent")}</span>
            <span class="tag">${esc(message.channel)}</span>
          </div>
        </div>
      </div>`).join("");
    deviceBody.innerHTML = banner + (items || `<div class="empty">${t("device.nothingSent")}</div>`);
    return;
  }

  if (state.deviceTab === "notes") {
    const items = (device.notes || []).map((note) => `
      <div class="note-card">
        <h3>${esc(note.title)}</h3>
        <p>${esc(note.body || "")}</p>
        <div class="note-date">${relDay(note.created_at)}</div>
      </div>`).join("");
    deviceBody.innerHTML = banner + (items || `<div class="empty">${t("device.noNotes")}</div>`);
    return;
  }

  if (state.deviceTab === "alarms") {
    const items = (device.alarms || []).map((alarm) => `
      <div class="alarm-row">
        <div>
          <div class="alarm-time">${esc(alarm.time)}</div>
          <div class="alarm-label">${esc(alarm.label)}</div>
        </div>
        <div class="toggle" aria-hidden="true"></div>
      </div>`).join("");
    deviceBody.innerHTML = banner + (items || `<div class="empty">${t("device.noReminders")}</div>`);
    return;
  }

  if (state.deviceTab === "calendar") {
    const items = (device.events || []).map((event) => {
      const date = fmtDay(event.start_at);
      return `
        <div class="event-row">
          <div class="event-date"><strong>${date.day}</strong><span>${esc(date.month)}</span></div>
          <div class="event-main">
            <div class="event-title">${esc(event.title)}</div>
            <div class="event-meta">${fmtTime(event.start_at)} · ${t("device.minutes", { count: event.duration_min })}</div>
          </div>
        </div>`;
    }).join("");
    deviceBody.innerHTML = banner + (items || `<div class="empty">${t("device.nothingScheduled")}</div>`);
    return;
  }

  const contacts = (device.contacts || []).map((contact) => `
    <div class="contact-row">
      <div class="contact-avatar">${initials(contact.name)}</div>
      <div class="contact-main">
        <div class="contact-name">${esc(contact.name)}</div>
        <div class="contact-meta">${esc(contact.relationship || t("device.contactFallback"))} · ${esc(contact.phone || t("device.noNumber"))}</div>
      </div>
    </div>`).join("");
  deviceBody.innerHTML = banner + (contacts || `<div class="empty">${t("device.noContacts")}</div>`);
}

/* -------------------------------------------------------------- overlays */

function setCallStatus(text) {
  const el = $("#callStatus");
  if (el) el.textContent = text;
}

function callProviderLabel() {
  return state.backend?.label || t("call.providerTeacher");
}

function resetCallChrome() {
  if (callPill) callPill.textContent = t("call.demo");
  if (callTalkBtn) {
    callTalkBtn.hidden = true;
    callTalkBtn.disabled = false;
    callTalkBtn.classList.remove("recording");
  }
  if (callConsentRow) callConsentRow.hidden = true;
  if (callConsent) callConsent.checked = false;
  if (callTranscript) {
    callTranscript.hidden = true;
    callTranscript.textContent = "";
  }
  if (callNote) callNote.textContent = t("call.noReal");
}

function openCall(action) {
  closeSidebar({ restoreFocus: false });
  closeSheets();
  langMenu.hidden = true;
  if (state.recording) cancelRecording();
  if ("speechSynthesis" in window) window.speechSynthesis.cancel();
  state.callMode = "phone";
  state.inCall = false;
  state.callConsentGranted = false;
  resetCallChrome();
  const overlay = $("#callOverlay");
  $("#callName").textContent = action.name || t("call.unknown");
  $("#callNumber").textContent = action.phone || "";
  $("#callAvatar").textContent = initials(action.name);
  setCallStatus(t("call.calling"));
  overlay.classList.add("open");
  overlay.setAttribute("aria-hidden", "false");

  clearInterval(state.callTimer);
  clearTimeout(state.callConnectTimer);
  state.callSeconds = 0;
  state.callConnectTimer = setTimeout(() => {
    if (state.callMode !== "phone") return;
    setCallStatus(t("call.connected"));
    state.callTimer = setInterval(() => {
      state.callSeconds += 1;
      const minutes = String(Math.floor(state.callSeconds / 60)).padStart(2, "0");
      const seconds = String(state.callSeconds % 60).padStart(2, "0");
      setCallStatus(t("call.connectedAt", { time: `${minutes}:${seconds}` }));
    }, 1000);
  }, 1600);
}

function openSolizacCall() {
  closeSheets();
  langMenu.hidden = true;
  if (state.recording) cancelRecording();
  if ("speechSynthesis" in window) window.speechSynthesis.cancel();
  const overlay = $("#callOverlay");
  state.callMode = "solizac";
  state.inCall = true;
  state.callConsentGranted = !isCloudBackend();
  resetCallChrome();
  if (callPill) callPill.textContent = t("call.solizac");
  $("#callName").textContent = "Solizac";
  $("#callNumber").textContent = t("call.voiceToVoice");
  $("#callAvatar").textContent = "S";
  setCallStatus(t("call.connecting"));
  if (callTalkBtn) callTalkBtn.hidden = false;
  if (micBtn) micBtn.disabled = true;
  if (callConsentRow) callConsentRow.hidden = !isCloudBackend();
  if (callConsentText) {
    callConsentText.textContent = t("call.consent", { provider: callProviderLabel() });
  }
  if (callNote) callNote.textContent = t("call.voiceNote");
  overlay.classList.add("open");
  overlay.setAttribute("aria-hidden", "false");
  clearInterval(state.callTimer);
  clearTimeout(state.callConnectTimer);
  state.callSeconds = 0;
  state.callConnectTimer = setTimeout(() => {
    if (state.callMode !== "solizac") return;
    setCallStatus(t("call.tapMic"));
  }, 700);
}

async function toggleCallTalk() {
  if (state.callMode !== "solizac" || state.busy) return;
  if (state.recording) {
    if (callTalkBtn) callTalkBtn.disabled = true;
    setCallStatus(t("call.transcribing"));
    try {
      const file = await finishVoiceRecording("call");
      state.file = file;
      state.attachmentId = null;
      state.attachmentMeta = {
        name: file.name,
        kind: "audio",
        size_bytes: file.size,
        chars: 0,
        status: "ready",
      };
      state.callConsentGranted = true;
      await sendMessage("");
      if (state.callMode === "solizac" && $("#callStatus")?.textContent === t("call.transcribing")) {
        setCallStatus(t("call.tapMic"));
      }
    } catch (error) {
      toast(error.message || t("call.transcribeError"));
      if (state.callMode === "solizac") setCallStatus(t("call.tapMic"));
    } finally {
      if (callTalkBtn) callTalkBtn.disabled = false;
    }
    return;
  }
  if (isCloudBackend() && !callConsent?.checked) {
    toast(t("call.tickConsent"));
    return;
  }
  state.callConsentGranted = true;
  try {
    await startRecording();
    if (callTalkBtn) callTalkBtn.classList.add("recording");
    setCallStatus(t("call.listening"));
  } catch (error) {
    const message = error.message || t("call.micNeeded");
    toast(message);
    showMicBanner(message);
    setCallStatus(t("call.tapMic"));
  }
}

function endCall() {
  const overlay = $("#callOverlay");
  const wasSolizac = state.callMode === "solizac";
  if (state.recording) cancelRecording();
  if ("speechSynthesis" in window) window.speechSynthesis.cancel();
  overlay.classList.remove("open");
  overlay.setAttribute("aria-hidden", "true");
  clearInterval(state.callTimer);
  clearTimeout(state.callConnectTimer);
  state.callTimer = null;
  state.callConnectTimer = null;
  state.callMode = null;
  state.inCall = false;
  state.callConsentGranted = false;
  resetCallChrome();
  if (micBtn) micBtn.disabled = false;
  toast(wasSolizac ? t("call.ended") : t("call.endedDemo"));
}

function openMessageDraft(action) {
  closeSidebar({ restoreFocus: false });
  closeSheets();
  langMenu.hidden = true;
  const overlay = $("#draftOverlay");
  const name = action.name || t("draft.newMessage");
  $("#draftName").textContent = name;
  $("#draftChannel").textContent = action.phone || t("draft.channel");
  $("#draftText").textContent = action.body || t("draft.none");

  const relevant = (state.device?.inbox || [])
    .filter((message) => message.sender === name)
    .slice(-3);
  const context = relevant.map((message) => `
    <div class="draft-message">
      <div class="draft-message-head">
        <strong>${esc(message.sender)}</strong>
        <span>${fmtTime(message.received_at)}</span>
      </div>
      <p>${esc(message.body)}</p>
    </div>`).join("");
  $("#draftContext").innerHTML = context || `<div class="empty">${t("draft.noRecent", { name: esc(name) })}</div>`;

  overlay.classList.add("open");
  overlay.setAttribute("aria-hidden", "false");
}

function closeMessageDraft() {
  const overlay = $("#draftOverlay");
  overlay.classList.remove("open");
  overlay.setAttribute("aria-hidden", "true");
}

/* ---------------------------------------------------------------- events */

function bindEvents() {
  sidebarMedia.addEventListener("change", onSidebarModeChange);
  syncSidebarA11y();
  sendBtn.addEventListener("click", () => sendMessage(input.value));
  if (signOutBtn) signOutBtn.addEventListener("click", signOut);
  if (devSignIn) devSignIn.addEventListener("click", devSignInNow);
  if (demoSignIn) demoSignIn.addEventListener("click", demoSignInNow);
  if (emailForm) emailForm.addEventListener("submit", startEmailCode);
  if (codeForm) codeForm.addEventListener("submit", verifyEmailCode);
  if (nameForm) nameForm.addEventListener("submit", registerAccount);
  if (codeResendBtn) {
    codeResendBtn.addEventListener("click", () => {
      if (state.pendingEmail) requestEmailCode(state.pendingEmail);
    });
  }
  if (codeBackBtn) codeBackBtn.addEventListener("click", backToEmail);
  if (nameBackBtn) nameBackBtn.addEventListener("click", backToEmail);
  if (codeInput) {
    codeInput.addEventListener("input", () => {
      const digits = codeInput.value.replace(/\D/g, "").slice(0, 6);
      if (codeInput.value !== digits) codeInput.value = digits;
    });
  }
  if (googleSignIn) {
    googleSignIn.addEventListener("click", () => {
      authScene("google");
    });
  }
  if (micRetryBtn) {
    micRetryBtn.addEventListener("click", () => {
      hideMicBanner();
      if (state.callMode === "solizac") {
        toggleCallTalk();
      } else {
        toggleMic();
      }
    });
  }
  if (micDismissBtn) micDismissBtn.addEventListener("click", hideMicBanner);
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      sendMessage(input.value);
    }
  });

  scenariosEl.addEventListener("click", (event) => {
    const chip = event.target.closest("[data-prompt]");
    if (chip && !state.busy) sendMessage(chip.dataset.prompt);
  });

  if (attachBtn) {
    attachBtn.addEventListener("click", () => {
      if (state.busy || state.recording) return;
      if (fileInput) fileInput.click();
    });
  }
  if (micBtn) {
    micBtn.addEventListener("click", toggleMic);
  }
  if (voiceCallBtn) {
    voiceCallBtn.addEventListener("click", () => {
      if (state.callMode === "solizac") {
        endCall();
      } else {
        openSolizacCall();
      }
    });
  }
  if (callTalkBtn) {
    callTalkBtn.addEventListener("click", toggleCallTalk);
  }
  if (callConsent) {
    callConsent.addEventListener("change", () => {
      state.callConsentGranted = !isCloudBackend() || !!callConsent.checked;
    });
  }
  if (fileInput) {
    fileInput.addEventListener("change", () => {
      const file = fileInput.files && fileInput.files[0];
      if (!file) return;
      const maxBytes = state.attachments?.max_bytes || (10 * 1024 * 1024);
      const formats = state.attachments?.formats || [];
      const lower = String(file.name || "").toLowerCase();
      const allowed = formats.some((fmt) => lower.endsWith(fmt));
      if (file.size > maxBytes) {
        toast(t("toast.fileTooLarge", { limit: state.attachments?.max_bytes_label || "10 MB" }));
        fileInput.value = "";
        return;
      }
      if (!allowed) {
        toast(t("toast.fileFormat"));
        fileInput.value = "";
        return;
      }
      state.file = file;
      renderAttachmentTray();
      uploadAttachment(file).catch((error) => {
        state.file = null;
        clearAttachmentUI();
        toast(error.message);
      });
    });
  }
  if (attachRemove) {
    attachRemove.addEventListener("click", () => clearAttachmentUI());
  }
  if (attachConsent) {
    attachConsent.addEventListener("change", () => {
      if (attachConsentRow) attachConsentRow.classList.toggle("on", attachConsent.checked);
    });
  }

  chat.addEventListener("submit", (event) => {
    if (event.target.id !== "guestNameForm") return;
    event.preventDefault();
    saveGuestName(event.target.querySelector("#guestNameInput")?.value || "");
  });

  chat.addEventListener("click", (event) => {
    const guestSkip = event.target.closest("[data-guest-skip]");
    if (guestSkip) {
      skipGuestName();
      return;
    }
    const guestEdit = event.target.closest("[data-guest-name]");
    if (guestEdit) {
      editGuestName();
      return;
    }
    const micPermit = event.target.closest("[data-mic-permit]");
    if (micPermit) {
      requestMicrophonePermission();
      return;
    }
    const dismissPrimer = event.target.closest("[data-dismiss-primer]");
    if (dismissPrimer) {
      markPermissionPrimerSeen();
      return;
    }
    const decision = event.target.closest("[data-decision]");
    if (decision) {
      const card = decision.closest(".perm-card");
      if (card) decidePermission(card.dataset.requestId, decision.dataset.decision, decision);
      return;
    }
    const manage = event.target.closest("[data-manage-access]");
    if (manage) {
      openTrust("access");
      return;
    }
    const draft = event.target.closest("[data-draft-msg]");
    if (draft) {
      useDraft(draft);
      return;
    }
    const retry = event.target.closest("[data-retry]");
    if (retry) window.location.reload();
    const attachment = event.target.closest("[data-delete-attachment]");
    if (attachment) deleteAttachmentNow(attachment);
  });

  $$("[data-trust-tab]").forEach((tab) => {
    tab.addEventListener("click", async () => {
      state.trustTab = tab.dataset.trustTab;
      syncTrustTabs();
      if (state.trustTab === "audit") await refreshAudit();
      if (state.trustTab === "access") {
        await refreshGrants();
        await refreshMicPermission();
      }
      if (state.trustTab === "memory") await refreshMemories();
      renderTrust();
    });
  });

  $$("[data-device-tab]").forEach((tab) => {
    tab.addEventListener("click", () => {
      state.deviceTab = tab.dataset.deviceTab;
      syncDeviceTabs();
      renderDevice();
    });
  });

  $$("[data-close]").forEach((button) => {
    button.addEventListener("click", () => {
      const sheet = document.getElementById(button.dataset.close);
      if (sheet) {
        sheet.classList.remove("open");
        sheet.setAttribute("aria-hidden", "true");
      }
    });
  });

  $("#trustBtn").addEventListener("click", () => openTrust(state.trustTab));
  $("#sideTrustBtn")?.addEventListener("click", () => {
    closeSidebar({ restoreFocus: false });
    openTrust(state.trustTab);
  });
  $("#sideWorkspaceBtn")?.addEventListener("click", () => {
    closeSidebar({ restoreFocus: false });
    openDevice(state.deviceTab);
  });
  $("#deviceBtn").addEventListener("click", () => openDevice(state.deviceTab));
  menuBtn?.addEventListener("click", toggleSidebar);
  sidebarCloseBtn?.addEventListener("click", () => closeSidebar());
  sidebarBackdrop?.addEventListener("click", () => closeSidebar());
  $("#endCallBtn").addEventListener("click", endCall);
  $("#draftCloseBtn").addEventListener("click", closeMessageDraft);

  engineBadge.addEventListener("click", () => {
    toast(state.backend?.detail || t("toast.engineUnavailable"));
  });

  langBtn.addEventListener("click", (event) => {
    event.stopPropagation();
    langMenu.hidden = !langMenu.hidden;
    langBtn.setAttribute("aria-expanded", String(!langMenu.hidden));
  });

  langMenu.addEventListener("click", (event) => {
    const button = event.target.closest("[data-lang]");
    if (!button) return;
    state.language = button.dataset.lang;
    localStorage.setItem("solizac.lang", state.language);
    updateLanguageUi({ refreshScenarios: true });
    langMenu.hidden = true;
    langBtn.setAttribute("aria-expanded", "false");
    const name = button.querySelector("span")?.textContent || "English";
    toast(t("toast.repliesIn", { name }) + (state.language === "lg" ? " · beta" : ""));
    input.focus();
  });

  authLang?.addEventListener("click", (event) => {
    // The sign-in screen has its own compact EN/FR switch because the topbar
    // menu is behind the auth gate. It changes the interface only; the chosen
    // language travels with the first message once the account is open.
    const button = event.target.closest("[data-lang]");
    if (!button) return;
    state.language = button.dataset.lang;
    localStorage.setItem("solizac.lang", state.language);
    updateLanguageUi();
  });

  document.addEventListener("click", (event) => {
    if (langMenu.hidden) return;
    if (event.target.closest("#langBtn") || event.target.closest("#langMenu")) return;
    langMenu.hidden = true;
    langBtn.setAttribute("aria-expanded", "false");
  });

  trustBody.addEventListener("click", async (event) => {
    const micPermit = event.target.closest("[data-mic-permit]");
    if (micPermit) {
      await requestMicrophonePermission();
      return;
    }
    const memoryButton = event.target.closest("[data-memory-del]");
    if (memoryButton) {
      try {
        await api(`/api/memories/${memoryButton.dataset.memoryDel}?${qs({ session_id: state.sessionId })}`, {
          method: "DELETE",
        });
        await refreshMemories();
        renderTrust();
        toast(t("trust.memoryDeleted"));
      } catch (error) {
        toast(error.message);
      }
      return;
    }

    const grantButton = event.target.closest("[data-grant-revoke]");
    if (grantButton) {
      try {
        await api(`/api/grants/${grantButton.dataset.grantRevoke}/revoke`, {
          method: "POST",
          body: JSON.stringify({ session_id: state.sessionId }),
        });
        await refreshGrants();
        renderTrust();
        toast(t("trust.accessRevoked"));
      } catch (error) {
        toast(error.message);
      }
      return;
    }

    const resetButton = event.target.closest("[data-reset-demo]");
    if (resetButton) {
      const confirmed = window.confirm(t("trust.resetConfirm"));
      if (!confirmed) return;
      try {
        await api("/api/demo/reset", { method: "POST" });
        localStorage.removeItem("solizac.session");
        localStorage.removeItem("solizac.lang");
        localStorage.removeItem("solizac.guestName");
        localStorage.removeItem("solizac.guestNameSkipped");
        window.location.reload();
      } catch (error) {
        toast(error.message);
      }
      return;
    }

    const deleteButton = event.target.closest("[data-delete-account]");
    if (deleteButton) {
      const input = $("#accountDeleteConfirm");
      const word = t("account.deleteConfirmWord");
      if (!input || input.value.trim().toUpperCase() !== word.toUpperCase()) return;
      deleteButton.disabled = true;
      const userId = state.user?.id;
      try {
        await api("/api/account", {
          method: "DELETE",
          body: JSON.stringify({ confirm: input.value.trim() }),
        });
        // Server data is gone; drop the browser's cached permission primer for
        // this account too so a later sign-up starts from a clean slate.
        if (userId) localStorage.removeItem(`solizac.permissions.${userId}`);
        localStorage.removeItem("solizac.session");
        window.location.replace("/");
      } catch (error) {
        deleteButton.disabled = false;
        toast(error.message || t("account.deleteFailed"));
      }
    }
  });

  trustBody.addEventListener("input", (event) => {
    if (event.target.id !== "accountDeleteConfirm") return;
    const button = trustBody.querySelector("[data-delete-account]");
    if (!button) return;
    button.disabled =
      event.target.value.trim().toUpperCase() !==
      t("account.deleteConfirmWord").toUpperCase();
  });

  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    if (!langMenu.hidden) {
      langMenu.hidden = true;
      langBtn.setAttribute("aria-expanded", "false");
    }
    closeSheets();
    if ($("#callOverlay").classList.contains("open")) endCall();
    if ($("#draftOverlay").classList.contains("open")) closeMessageDraft();
    if (sidebar.classList.contains("open")) closeSidebar();
  });
}

init();
