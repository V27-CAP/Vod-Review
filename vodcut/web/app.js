"use strict";
const $ = (id) => document.getElementById(id);

const dict = {
  local: ["Estúdio local", "Local studio"],
  workspace: ["Workspace de edição", "Editing workspace"],
  desk: ["Mesa de cortes", "Review desk"],
  import: ["Carregar VOD", "Load VOD"],
  export: ["Exportar cortes", "Export clips"],
  monitor: ["Prévia do corte", "Clip preview"],
  queue: ["Cortes sugeridos", "Suggested clips"],
  signal: ["Atividade ao longo da live", "Activity across the stream"],
  emptyMonitor: ["Nenhuma VOD carregada", "No VOD loaded"],
  emptyMonitorSub: [
    "Carregue uma gravação para encontrar os melhores trechos.",
    "Load a recording to find its highlights.",
  ],
  inspector: ["Ajustar corte", "Trim clip"],
  source: [
    "Arquivo de vídeo · MP4, MKV ou MOV",
    "Video file · MP4, MKV or MOV",
  ],
  chatfile: ["Log do chat (opcional)", "Chat log (optional)"],
  browse: ["Procurar", "Browse"],
  preset: ["Estilo de edição", "Editing preset"],
  preset_short_clips: ["Cortes curtos (Shorts / Reels)", "Short Clips"],
  preset_funny_moments: ["Momentos engraçados", "Funny Moments"],
  preset_best_moments: ["Melhores momentos (Compilado)", "Best Moments"],
  outputLanguage: ["Idioma dos títulos e IA", "Titles & AI language"],
  langEn: ["English", "English"],
  langPt: ["Português (BR)", "Português (BR)"],
  modules: ["Sinais de detecção", "Detection signals"],
  audio: ["Áudio", "Audio"],
  transcription: ["Transcrição local", "Local transcription"],
  visual: ["Mudanças visuais", "Visual changes"],
  facecam: ["Reações na facecam", "Facecam reactions"],
  voice_isolation: ["Isolamento de voz", "Voice isolation"],
  judge: ["Análise por IA", "AI review"],
  audioSpeech: ["Áudio OBS e fala", "OBS audio & speech"],
  audioTrack: ["Faixa de áudio (OBS)", "Audio track (OBS)"],
  audioTrackAuto: ["Automático (faixa 1)", "Auto (track 1)"],
  readTracks: ["Ler faixas", "Read tracks"],
  readingTracks: ["Lendo faixas…", "Reading tracks…"],
  tracksLoaded: ["faixas encontradas.", "tracks found."],
  trackOneLoaded: ["1 faixa encontrada.", "1 track found."],
  noTracksFound: ["Nenhuma faixa de áudio encontrada.", "No audio tracks found."],
  pathRequired: ["Informe o caminho do vídeo primeiro.", "Enter a video path first."],
  speechLanguage: ["Idioma falado na live", "Spoken stream language"],
  speechAuto: ["Detectar automaticamente", "Auto-detect"],
  speechPt: ["Português", "Portuguese"],
  speechEn: ["Inglês", "English"],
  speechJa: ["Japonês", "Japanese"],
  speechEs: ["Espanhol", "Spanish"],
  fastTranscription: ["Transcrição rápida", "Fast transcription"],
  fastTranscriptionHelp: [
    "Mais veloz na CPU (beam 1), com leve perda de precisão.",
    "Faster on CPU (beam 1), slightly less accurate.",
  ],
  aiSettings: ["Configurações da IA", "AI provider settings"],
  aiProvider: ["Provedor", "Provider"],
  aiEndpoint: ["Endpoint da API", "API endpoint"],
  aiModel: ["Modelo", "Model"],
  aiApiKey: ["Chave da API (opcional)", "API key (optional)"],
  aiKeyPlaceholder: [
    "Deixe em branco para usar a variável de ambiente",
    "Leave blank to use environment variable",
  ],
  aiVision: ["Visão na facecam", "Facecam vision"],
  aiVisionHelp: [
    "Envia um recorte da facecam para modelos com visão.",
    "Sends a facecam crop to vision-capable models.",
  ],
  aiUnavailable: [
    "A IA não respondeu durante a análise — os resultados locais foram mantidos.",
    "AI review was unavailable during analysis — local results were kept.",
  ],
  limit: ["Máx. de cortes", "Max. clips"],
  min: ["Mínimo (s)", "Minimum (s)"],
  max: ["Máximo (s)", "Maximum (s)"],
  analyze: ["Analisar VOD", "Analyze VOD"],
  format: ["Formatos", "Formats"],
  sequence: ["Resolução da sequência XML", "XML sequence resolution"],
  match: ["Igual à fonte", "Match source"],
  all: ["Todos", "All"],
  approved: ["Aprovados", "Approved"],
  rejected: ["Descartados", "Rejected"],
  pending: ["Pendente", "Pending"],
  category: ["Categoria", "Category"],
  cat_all: ["Todas", "All"],
  cat_funny: ["Engraçado", "Funny"],
  cat_intense: ["Intenso", "Intense"],
  cat_cute: ["Fofo", "Cute"],
  cat_story: ["História marcante", "Memorable story"],
  contextNote: ["Contexto", "Context note"],
  description: ["Descrição / legenda", "Description / caption"],
  hashtags: ["Hashtags", "Hashtags"],
  copyPost: ["Copiar post", "Copy post"],
  postCopied: ["Post copiado para a área de transferência.", "Post copied to clipboard."],
  copyFailed: ["Não foi possível copiar o post.", "Could not copy post."],
  emptyQueue: ["Nenhum highlight ainda", "No highlights yet"],
  emptyQueueSub: [
    "Os trechos sugeridos aparecem aqui após a análise.",
    "Suggested moments will appear here after analysis.",
  ],
  emptyFilter: ["Nenhum corte neste filtro", "No clips in this filter"],
  noHits: ["Nenhum pico atingiu o limite", "No peaks reached the threshold"],
  noHitsSub: [
    "Ajuste os sinais ou o limite no config.toml e analise novamente.",
    "Adjust the signals or threshold in config.toml and analyze again.",
  ],
  choose: [
    "Selecione um highlight para revisar seus limites, sinais e transcrição.",
    "Select a highlight to review its timing, signals and transcript.",
  ],
  none: ["Nenhuma fonte selecionada", "No source selected"],
  selectClip: ["Selecione um corte", "Select a clip"],
  name: ["Nome do corte", "Clip name"],
  start: ["Início (s)", "Start (s)"],
  end: ["Fim (s)", "End (s)"],
  save: ["Salvar ajustes", "Save changes"],
  approve: ["Aprovar corte", "Approve clip"],
  reject: ["Descartar", "Reject"],
  peak: ["Pico", "Peak"],
  transcript: ["Transcrição", "Transcript"],
  noWords: [
    "Sem fala transcrita neste intervalo.",
    "No transcribed speech in this range.",
  ],
  cancel: ["Interromper", "Stop"],
  open: ["Abrir pasta", "Open folder"],
  dismiss: ["Fechar aviso", "Dismiss notice"],
  saved: ["Ajustes salvos.", "Changes saved."],
  done: ["Exportação concluída", "Export complete"],
  probe: ["Leitura", "Source"],
  extract: ["Extração", "Extraction"],
  transcribe: ["Transcrição", "Transcription"],
  rank: ["Ranking", "Ranking"],
  chat: ["Chat", "Chat"],
  preparing: ["Preparando prévia…", "Preparing preview…"],
  previewError: [
    "A prévia falhou. Confira o arquivo de origem e o FFmpeg.",
    "Preview failed. Check the source file and FFmpeg.",
  ],
  durationError: [
    "O máximo precisa ser igual ou maior que o mínimo.",
    "Maximum must be at least the minimum.",
  ],
  signalError: [
    "Ative ao menos um sinal de detecção ou informe o log do chat.",
    "Enable at least one detection signal or provide a chat log.",
  ],
  formatError: ["Selecione um formato.", "Select a format."],
  score: ["Pontuação", "Score"],
  loudness: ["Volume", "Loudness"],
  change: ["Energia", "Energy"],
  vocal: ["Vocal", "Vocal"],
  chat_rate: ["Ritmo do chat", "Chat rate"],
  chat_laugh: ["Risadas", "Chat laughter"],
  chat_users: ["Participantes", "Chatters"],
  motion: ["Movimento", "Motion"],
  ctx: ["Há fala antes e depois do pico.", "Speech surrounds the peak."],
  loading: ["Iniciando…", "Starting…"],
  render: ["Renderização", "Rendering"],
  hero1: ["Sua live em", "Turn your stream into"],
  hero2: ["bons cortes.", "great clips."],
  intro: [
    "Abra uma gravação para encontrar reações, piadas e surpresas que merecem virar um corte.",
    "Open a recording to find reactions, jokes and surprises worth clipping.",
  ],
  startHere: ["Selecionar gravação", "Choose a recording"],
  workflow: ["Como funciona", "How it works"],
  loadStep: ["Carregue sua live", "Load your stream"],
  reviewStep: ["Escolha os momentos", "Pick your moments"],
  exportStep: ["Finalize no Premiere", "Finish in Premiere"],
  loadStepHelp: [
    "Escolha um vídeo do seu computador. Se tiver o chat da live, adicione-o para ajudar na busca.",
    "Choose a video on your computer. Add the stream chat if you have it to help find reactions.",
  ],
  reviewStepHelp: [
    "Assista às sugestões, ajuste onde cada corte começa e termina e aprove seus favoritos.",
    "Preview the suggestions, trim their start and end points and approve your favorites.",
  ],
  exportStepHelp: [
    "Exporte os aprovados como uma sequência para editar ou salve cada trecho em MP4.",
    "Export approved clips as an editing sequence or save each one as an MP4.",
  ],
  setupIntro: [
    "Escolha a gravação original e o estilo de edição. O áudio e a fala são analisados localmente.",
    "Choose your original recording and editing preset. Audio and speech are analyzed locally.",
  ],
  advanced: ["Ajustar a detecção", "Customize detection"],
  advancedHint: [
    "Escolha quais pistas procurar, faixa de áudio OBS, duração e IA opcional.",
    "Choose which signals to detect, OBS audio track, clip lengths and optional AI.",
  ],
  audioHelp: [
    "Procura picos de volume e reações vocais.",
    "Looks for volume changes and vocal reactions.",
  ],
  transcriptionHelp: [
    "Usa as falas para dar contexto ao corte.",
    "Uses dialogue to find context for a clip.",
  ],
  visualHelp: [
    "Procura mudanças de cena. Pode demorar mais.",
    "Looks for scene changes. May take longer.",
  ],
  facecamHelp: [
    "Detecta expressões na facecam quando configurada.",
    "Detects facecam/avatar reactions when configured.",
  ],
  voice_isolationHelp: [
    "Reduz som do jogo para destacar a voz do streamer.",
    "Reduces game audio to isolate streamer speech.",
  ],
  judgeHelp: [
    "Avalia o humor, cria títulos e legendas com IA local ou na nuvem.",
    "Rates humor and generates titles/captions with local or cloud AI.",
  ],
  queueHint: [
    "Selecione um trecho para assistir. A pontuação indica a força das pistas encontradas.",
    "Select a clip to watch. Its score reflects the strength of the detected signals.",
  ],
  awaitApproval: [
    "Aprove um corte para liberar a exportação.",
    "Approve a clip to enable export.",
  ],
  exportReady: ["cortes prontos para exportar", "clips ready to export"],
  readyOne: ["1 corte pronto para exportar", "1 clip ready to export"],
  editHint: [
    "Os tempos são medidos desde o início da live. Mantenha o pico dentro do corte.",
    "Times are measured from the start of the stream. Keep the peak inside the clip.",
  ],
  fmtxml: ["Sequência do Premiere", "Premiere sequence"],
  fmtmp4: ["Vídeos MP4", "MP4 videos"],
  fmtposts: ["Posts prontos (posts.txt)", "Ready posts (posts.txt)"],
  fmtcsv: ["Planilha CSV", "CSV spreadsheet"],
  fmtjson: ["Dados JSON", "JSON data"],
  helpxml: [
    "Importe o XML no Premiere para continuar a edição.",
    "Import the XML in Premiere to continue editing.",
  ],
  helpmp4: [
    "Um arquivo de vídeo para cada corte aprovado.",
    "One video file for each approved clip.",
  ],
  helpposts: [
    "Títulos, descrições, contexto e hashtags prontos para copiar.",
    "Titles, captions, context notes and hashtags ready to copy.",
  ],
  helpcsv: [
    "Nomes, tempos e notas em uma tabela.",
    "Clip names, timings and scores in a table.",
  ],
  helpjson: [
    "Lista de cortes para scripts e outras ferramentas.",
    "Clip list for scripts and other tools.",
  ],
  evidenceTitle: ["Por que este trecho?", "Why this clip?"],
  step1: ["ETAPA 01", "STEP 01"],
  step2: ["ETAPA 02", "STEP 02"],
  step3: ["ETAPA 03", "STEP 03"],
  analysisTitle: ["Analisando sua gravação", "Analyzing your recording"],
  packingTitle: ["Preparando os cortes", "Preparing your clips"],
  waitHint: [
    "Mantenha o estúdio aberto. Acompanhe o progresso de cada etapa abaixo.",
    "Keep the studio open. Follow each stage below.",
  ],
  appearance: ["Tema", "Theme"],
  red: ["Vermelho", "Red"],
  dark: ["Escuro", "Dark"],
  light: ["Claro", "Light"],
};

const PROVIDER_DEFAULTS = {
  lmstudio: {
    endpoint: "http://127.0.0.1:1234/v1/chat/completions",
    model: "local-model",
  },
  ollama: {
    endpoint: "http://127.0.0.1:11434/v1/chat/completions",
    model: "llama3.2",
  },
  openai: {
    endpoint: "https://api.openai.com/v1/chat/completions",
    model: "gpt-4o-mini",
  },
  gemini: {
    endpoint: "https://generativelanguage.googleapis.com/v1beta",
    model: "gemini-2.5-flash",
  },
};

const FALLBACK_PRESETS = {
  short_clips: { top_n: 20, min_seconds: 15, max_seconds: 90 },
  funny_moments: { top_n: 60, min_seconds: 5, max_seconds: 55 },
  best_moments: { top_n: 45, min_seconds: 10, max_seconds: 240 },
};

const CATEGORIES = ["funny", "intense", "cute", "story"];
const MODULE_KEYS = [
  "audio",
  "transcription",
  "voice_isolation",
  "visual",
  "facecam",
  "judge",
];

const themeOptions = [...document.querySelectorAll("#themes input")];
function setTheme(value) {
  const chosen =
    themeOptions.find((option) => option.value === value) || themeOptions[0];
  chosen.checked = true;
  document.documentElement.dataset.theme = chosen.value;
  const color = getComputedStyle(document.documentElement)
    .getPropertyValue("--mast")
    .trim();
  document.querySelector('meta[name="theme-color"]').content = color;
}
setTheme(localStorage.getItem("vodcut-theme"));
$("themes").onchange = (event) => {
  setTheme(event.target.value);
  localStorage.setItem("vodcut-theme", event.target.value);
  waveform();
};

let lang = localStorage.getItem("vodcut-lang") === "en" ? "en" : "pt";
const t = (k) => dict[k]?.[lang === "en" ? 1 : 0] ?? k;
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const icons = {
  folder: "M3 6h6l2 2h10v11H3z M3 6V4h6l2 2",
  cut: "M5 5a2.5 2.5 0 1 0 .1 0 M5 15a2.5 2.5 0 1 0 .1 0 M8 8l12 11 M8 16L20 5",
  out: "M12 14V3m-4 4 4-4 4 4M5 13v7h14v-7",
  plus: "M12 5v14M5 12h14",
  monitor: "M3 4h18v13H3zM8 21h8m-4-4v4",
  stack: "m12 3 9 5-9 5-9-5Zm-9 9 9 5 9-5m-18 4 9 5 9-5",
  sliders: "M4 7h4m4 0h8M4 17h10m4 0h2M8 4h4v6H8zM14 14h4v6h-4z",
};
const icon = (k) =>
  '<svg aria-hidden="true" class="icon" viewBox="0 0 24 24"><path d="' +
  (icons[k] || "") +
  '"/></svg>';

let state = { project: null, job: {}, defaults: {}, judge: {}, presets: {} },
  selected = null,
  filter = "all",
  catFilter = "all",
  currentMedia = "",
  ready = false;

const project = () => state.project,
  clips = () => project()?.clips ?? [],
  clip = () => clips().find((c) => c.id === selected);

const clock = (sec) => {
  if (!Number.isFinite(sec)) return "00:00:00";
  const total = Math.max(0, Math.floor(sec));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  return (
    String(h).padStart(2, "0") +
    ":" +
    String(m).padStart(2, "0") +
    ":" +
    String(s).padStart(2, "0")
  );
};

const accepted = () => clips().filter((c) => c.status === "approved").length;

function filteredClips() {
  return clips().filter((c) => {
    const statusOk = filter === "all" || c.status === filter;
    if (!statusOk) return false;
    if (catFilter === "all") return true;
    const primary = c.category || "funny";
    const cats = Array.isArray(c.categories) ? c.categories : [primary];
    return primary === catFilter || cats.includes(catFilter);
  });
}

async function api(path, data) {
  const opts =
    data === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-VODCut": "local" },
          body: JSON.stringify(data),
        };
  const response = await fetch("/api/" + path, opts);
  if (!response.ok) {
    const problem = await response.json().catch(() => ({}));
    throw Error(
      typeof problem.detail === "string" ? problem.detail : response.statusText,
    );
  }
  return response.json();
}

function notice(message, { dismissible = false, actions = [] } = {}) {
  const box = $("notice");
  box.hidden = !message;
  box.textContent = "";
  if (!message) return;
  const text = document.createElement("span");
  text.textContent = message;
  box.append(text);
  for (const act of actions) box.append(act);
  if (dismissible) {
    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "notice-dismiss";
    closeBtn.setAttribute("aria-label", t("dismiss"));
    closeBtn.textContent = "×";
    closeBtn.onclick = () => {
      notice("");
      api("notice-dismiss", {}).catch(() => {});
    };
    box.append(closeBtn);
  }
}

function localize() {
  document.documentElement.lang = lang === "pt" ? "pt-BR" : "en";
  $("lang").textContent = lang === "pt" ? "EN" : "PT";
  document
    .querySelectorAll("[data-t]")
    .forEach((e) => (e.textContent = t(e.dataset.t)));
  document
    .querySelectorAll("[data-icon]")
    .forEach((e) => (e.innerHTML = icon(e.dataset.icon)));
  const keyInput = $("ai_api_key");
  if (keyInput) keyInput.placeholder = t("aiKeyPlaceholder");
}

function waveform() {
  const node = $("wave"),
    w = node.clientWidth,
    h = node.clientHeight,
    ratio = window.devicePixelRatio || 1;
  if (!w) return;
  node.width = w * ratio;
  node.height = h * ratio;
  const palette = getComputedStyle(document.documentElement);
  const ctx = node.getContext("2d");
  ctx.scale(ratio, ratio);
  const curve = project()?.curve || [],
    duration = project()?.meta.duration || 1,
    c = clip();
  if (c) {
    ctx.fillStyle = palette.getPropertyValue("--wave-fill").trim();
    ctx.fillRect(
      (w * c.start) / duration,
      0,
      (w * (c.end - c.start)) / duration,
      h,
    );
  }
  for (let x = 0; x < w; x += 4) {
    const v =
      curve[Math.min(curve.length - 1, Math.floor((x / w) * curve.length))] ||
      0;
    ctx.fillStyle = curve.length
      ? palette.getPropertyValue("--accent").trim()
      : "#46454b";
    const bar = Math.max(2, v * (h - 4));
    ctx.fillRect(x, (h - bar) / 2, 2, bar);
  }
  if (c) {
    ctx.fillStyle = palette.getPropertyValue("--accent").trim();
    ctx.fillRect((w * c.peak) / duration, 0, 1, h);
  }
}

function mediaURL(c, kind) {
  return (
    "/api/media/" +
    encodeURIComponent(project().project) +
    "/" +
    encodeURIComponent(c.id) +
    "/" +
    encodeURIComponent(kind)
  );
}

function captureDraft() {
  const form = $("editform");
  if (!form || !selected) return null;
  return {
    id: selected,
    name: $("edit-name")?.value,
    start: $("edit-start")?.value,
    end: $("edit-end")?.value,
    category: $("edit-category")?.value,
    context_note: $("edit-context")?.value,
    description: $("edit-description")?.value,
    hashtags: $("edit-hashtags")?.value,
  };
}

function formatCurrentPost(p) {
  const title = ($("edit-name")?.value || "").trim();
  const description = ($("edit-description")?.value || "").trim();
  const contextNote = ($("edit-context")?.value || "").trim();
  const tags = ($("edit-hashtags")?.value || "").trim();
  const postLang = p?.meta?.output_language || lang;
  const blocks = [];
  if (title) blocks.push(title);
  if (description) blocks.push(description);
  if (contextNote) {
    blocks.push((postLang === "en" ? "Context: " : "Contexto: ") + contextNote);
  }
  if (tags) blocks.push(tags);
  return blocks.join("\n\n");
}

async function copyText(text) {
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // Fallback below for non-secure contexts
    }
  }
  const area = document.createElement("textarea");
  area.value = text;
  area.setAttribute("readonly", "");
  area.style.position = "fixed";
  area.style.opacity = "0";
  document.body.append(area);
  area.select();
  let ok = false;
  try {
    ok = document.execCommand("copy");
  } catch {
    ok = false;
  } finally {
    area.remove();
  }
  return ok;
}

function draw(draft = null) {
  const p = project(),
    c = clip(),
    busy = !!state.job.busy;
  document.body.classList.toggle("welcome", !p);
  $("start").disabled = busy || !ready;
  $("import").disabled = busy || !ready;
  $("reviewHint").textContent = accepted()
    ? accepted() === 1
      ? t("readyOne")
      : accepted() + " " + t("exportReady")
    : t("awaitApproval");
  $("export").disabled = busy || !accepted();
  $("source").textContent = p ? p.meta.path : t("none");
  $("format").textContent = p ? p.meta.width + " × " + p.meta.height : "—";
  $("count").textContent = clips().length;
  $("total").textContent = p ? clock(p.meta.duration) : "--:--:--";
  $("timecode").textContent = c
    ? clock(c.start + ($("video").currentTime || 0))
    : "00:00:00";

  const aiWarn = $("aiWarn");
  const showAiWarn = Boolean(p?.meta?.ai_unavailable);
  aiWarn.hidden = !showAiWarn;
  aiWarn.textContent = showAiWarn ? t("aiUnavailable") : "";

  $("tabs").innerHTML = ["all", "approved", "rejected"]
    .map(
      (k) =>
        '<button class="' +
        (filter === k ? "active" : "") +
        '" data-filter="' +
        esc(k) +
        '">' +
        esc(t(k)) +
        "</button>",
    )
    .join("");

  $("catTabs").innerHTML = ["all", ...CATEGORIES]
    .map(
      (k) =>
        '<button class="' +
        (catFilter === k ? "active" : "") +
        '" data-cat="' +
        esc(k) +
        '">' +
        esc(t("cat_" + k)) +
        "</button>",
    )
    .join("");

  const list = filteredClips();
  $("cards").innerHTML = list
    .map((x) => {
      const catKey = CATEGORIES.includes(x.category) ? x.category : "funny";
      return (
        '<button class="card ' +
        (x.id === selected ? "active" : "") +
        '" data-id="' +
        esc(x.id) +
        '"><img alt="" src="' +
        esc(mediaURL(x, "thumb")) +
        '"><span class="info"><strong>' +
        esc(x.name) +
        "</strong><small>" +
        esc(clock(x.start)) +
        " – " +
        esc(clock(x.end)) +
        " · " +
        esc(t(x.status)) +
        ' <em class="cat-badge">' +
        esc(t("cat_" + catKey)) +
        '</em></small></span><span class="score">' +
        Math.round((Number(x.score) || 0) * 100) +
        "</span></button>"
      );
    })
    .join("");

  if (!list.length) {
    const anyFilter = filter !== "all" || catFilter !== "all";
    const title = anyFilter ? "emptyFilter" : p ? "noHits" : "emptyQueue";
    $("cards").innerHTML =
      '<div class="empty"><i>' +
      icon("stack") +
      "</i><h3>" +
      esc(t(title)) +
      "</h3><p>" +
      (anyFilter ? "" : esc(t(p ? "noHitsSub" : "emptyQueueSub"))) +
      "</p></div>";
  }

  $("emptyScreen").hidden = !!c;
  $("video").hidden = !c;
  $("emptyScreen").querySelector("h3").textContent = t(
    p ? "selectClip" : "emptyMonitor",
  );
  $("emptyScreen").querySelector("p").textContent = p
    ? ""
    : t("emptyMonitorSub");
  const url = c
    ? mediaURL(c, "preview") + "?range=" + c.start + "-" + c.end
    : "";
  if (url !== currentMedia) {
    currentMedia = url;
    if (url) {
      $("video").src = url;
      $("format").textContent = t("preparing");
    } else {
      $("video").removeAttribute("src");
      $("video").load();
    }
  }
  $("clipid").textContent = c ? "#" + c.id.slice(1) : "—";
  if (c) {
    const useDraft = draft && draft.id === c.id;
    const valName = useDraft ? draft.name : c.name;
    const valStart = useDraft ? draft.start : c.start;
    const valEnd = useDraft ? draft.end : c.end;
    const valCategory = useDraft
      ? draft.category
      : CATEGORIES.includes(c.category)
        ? c.category
        : "funny";
    const valContext = useDraft ? draft.context_note : c.context_note || "";
    const valDesc = useDraft ? draft.description : c.description || "";
    const rawTags = Array.isArray(c.hashtags)
      ? c.hashtags.join(" ")
      : c.hashtags || "";
    const valTags = useDraft ? draft.hashtags : rawTags;

    $("editor").innerHTML =
      '<p class="trimHelp">' +
      esc(t("editHint")) +
      '</p><form id="editform"><div class="editgrid">' +
      [
        ["name", "text", valName],
        ["start", "number", valStart],
        ["end", "number", valEnd],
      ]
        .map(
          ([k, type, value]) =>
            "<label><span>" +
            esc(t(k)) +
            '</span><input id="edit-' +
            esc(k) +
            '" type="' +
            esc(type) +
            '" ' +
            (type === "number" ? 'step="any" min="0"' : 'maxlength="160"') +
            ' required value="' +
            esc(value) +
            '"></label>',
        )
        .join("") +
      '</div><div class="postgrid"><label><span>' +
      esc(t("category")) +
      '</span><select id="edit-category">' +
      CATEGORIES.map(
        (cat) =>
          '<option value="' +
          esc(cat) +
          '"' +
          (valCategory === cat ? " selected" : "") +
          ">" +
          esc(t("cat_" + cat)) +
          "</option>",
      ).join("") +
      "</select></label><label><span>" +
      esc(t("hashtags")) +
      '</span><input id="edit-hashtags" type="text" value="' +
      esc(valTags) +
      '"></label><label class="fullspan"><span>' +
      esc(t("contextNote")) +
      '</span><textarea id="edit-context" rows="2">' +
      esc(valContext) +
      '</textarea></label><label class="fullspan"><span>' +
      esc(t("description")) +
      '</span><textarea id="edit-description" rows="2">' +
      esc(valDesc) +
      '</textarea></label></div><div class="reviewline"><span class="mono">' +
      esc(t("peak")) +
      " " +
      esc(clock(c.peak)) +
      " · " +
      esc(t("score")) +
      " " +
      Math.round((Number(c.score) || 0) * 100) +
      '/100</span><button id="copyPost" type="button">' +
      esc(t("copyPost")) +
      "</button>" +
      [
        ["save", c.status],
        ["reject", "rejected"],
        ["approve", "approved"],
      ]
        .map(
          ([k, status]) =>
            "<button " +
            (busy ? "disabled " : "") +
            'class="' +
            (k === "approve" ? "primary" : "") +
            '" data-status="' +
            esc(status) +
            '">' +
            esc(t(k)) +
            "</button>",
        )
        .join("") +
      '</div></form><div class="evidence"><h3>' +
      esc(t("evidenceTitle")) +
      "</h3><strong>" +
      esc(c.reason?.[lang] ?? "") +
      "</strong><p>" +
      (c.context ? esc(t("ctx")) : "") +
      '</p><div class="chips">' +
      Object.entries(c.breakdown || {})
        .map(
          ([k, v]) =>
            "<span>" +
            esc(t(k)) +
            " " +
            Math.round((Number(v) || 0) * 100) +
            "</span>",
        )
        .join("") +
      "</div><strong>" +
      esc(t("transcript")) +
      "</strong><p>" +
      esc(c.transcript || t("noWords")) +
      "</p></div>";

    $("copyPost").onclick = async () => {
      const ok = await copyText(formatCurrentPost(p));
      notice(t(ok ? "postCopied" : "copyFailed"), { dismissible: true });
    };

    $("editform").onsubmit = async (e) => {
      e.preventDefault();
      try {
        await api("clip/" + encodeURIComponent(c.id), {
          project: p.project,
          run: p.run,
          name: $("edit-name").value,
          start: Number($("edit-start").value),
          end: Number($("edit-end").value),
          status: e.submitter?.dataset.status ?? c.status,
          category: $("edit-category").value,
          context_note: $("edit-context").value,
          description: $("edit-description").value,
          hashtags: $("edit-hashtags").value,
        });
        await refresh();
        notice(t("saved"), { dismissible: true });
      } catch (err) {
        notice(err.message, { dismissible: true });
      }
    };
  } else {
    $("editor").innerHTML = "<p>" + esc(t("choose")) + "</p>";
  }
  waveform();
}

function jobStatus() {
  const job = state.job || {};
  $("jobs").hidden = !job.busy;
  if (job.busy) {
    $("jobs").innerHTML =
      "<h2>" +
      esc(t(job.steps?.export !== undefined ? "packingTitle" : "analysisTitle")) +
      "</h2><p>" +
      esc(t("waitHint")) +
      '</p><div class="jobline">' +
      (Object.entries(job.steps || {})
        .map(([k, v]) => {
          const pct = Math.max(0, Math.min(1, Number(v) || 0));
          return (
            "<span>" +
            esc(t(k)) +
            " " +
            Math.round(pct * 100) +
            '% <progress max="1" value="' +
            pct +
            '"></progress></span>'
          );
        })
        .join("") || esc(t("loading"))) +
      '<button id="stop">' +
      esc(t("cancel")) +
      "</button></div>";
    $("stop").onclick = () =>
      api("cancel", {}).catch((e) => notice(e.message, { dismissible: true }));
  } else if (job.error) {
    notice(job.error, { dismissible: true });
  } else if (job.result) {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = t("open");
    b.onclick = () =>
      api("open-export", {}).catch((e) =>
        notice(e.message, { dismissible: true }),
      );
    notice(t("done") + " · " + job.result, { dismissible: true, actions: [b] });
  }
}

async function refresh() {
  const previous = project()?.project,
    prevRun = project()?.run;
  state = await api("state");
  ready = true;
  if (previous !== project()?.project || prevRun !== project()?.run) {
    filter = "all";
    catFilter = "all";
  }
  const shown = filteredClips();
  if (!shown.some((x) => x.id === selected)) selected = shown[0]?.id ?? null;
  jobStatus();
  draw();
}

$("lang").onclick = () => {
  const draft = captureDraft();
  lang = lang === "pt" ? "en" : "pt";
  localStorage.setItem("vodcut-lang", lang);
  localize();
  draw(draft);
  jobStatus();
};

$("tabs").onclick = (e) => {
  const b = e.target.closest("button");
  if (b) {
    filter = b.dataset.filter;
    selected = filteredClips()[0]?.id ?? null;
    draw();
  }
};

$("catTabs").onclick = (e) => {
  const b = e.target.closest("button");
  if (b) {
    catFilter = b.dataset.cat;
    selected = filteredClips()[0]?.id ?? null;
    draw();
  }
};

$("cards").onclick = (e) => {
  const b = e.target.closest("button[data-id]");
  if (b) {
    selected = b.dataset.id;
    draw();
  }
};

$("video").onloadedmetadata = () => {
  const m = project()?.meta;
  if (m) $("format").textContent = m.width + " × " + m.height;
};
$("video").ontimeupdate = () => {
  if (clip())
    $("timecode").textContent = clock(clip().start + $("video").currentTime);
};
$("video").onerror = () => {
  if (currentMedia) notice(t("previewError"), { dismissible: true });
};

function applyPresetInputs(presetName) {
  const spec =
    state.presets?.[presetName] ||
    FALLBACK_PRESETS[presetName] ||
    FALLBACK_PRESETS.short_clips;
  $("top_n").value = spec.top_n;
  $("min_seconds").value = spec.min_seconds;
  $("max_seconds").value = spec.max_seconds;
}

function resetAudioTracks() {
  const select = $("audio_track");
  select.innerHTML = "";
  const opt = document.createElement("option");
  opt.value = "-1";
  opt.textContent = t("audioTrackAuto");
  select.append(opt);
  select.value = "-1";
  $("trackHint").textContent = "";
}

function syncAiSettingsState() {
  const enabled = Boolean($("opt-judge")?.checked);
  $("aiSettings").classList.toggle("dimmed", !enabled);
}

$("preset").onchange = () => applyPresetInputs($("preset").value);

$("ai_provider").onchange = () => {
  const defaults = PROVIDER_DEFAULTS[$("ai_provider").value];
  if (defaults) {
    $("ai_endpoint").value = defaults.endpoint;
    $("ai_model").value = defaults.model;
  }
};

$("probeTracks").onclick = async () => {
  const rawPath = $("path").value.trim().replace(/^"|"$/g, "");
  const errBox = $("setup").querySelector(".error");
  errBox.textContent = "";
  if (!rawPath) {
    errBox.textContent = t("pathRequired");
    return;
  }
  const btn = $("probeTracks");
  btn.disabled = true;
  $("trackHint").textContent = t("readingTracks");
  try {
    const meta = await api("probe", { path: rawPath });
    const tracks = Array.isArray(meta.audio_tracks) ? meta.audio_tracks : [];
    const select = $("audio_track");
    const prev = select.value;
    select.innerHTML = "";
    const autoOpt = document.createElement("option");
    autoOpt.value = "-1";
    autoOpt.textContent = t("audioTrackAuto");
    select.append(autoOpt);
    tracks.forEach((tr, idx) => {
      const opt = document.createElement("option");
      opt.value = String(idx);
      const parts = [
        "Track " + (idx + 1),
        tr.title ? "— " + tr.title : "",
        tr.language ? "[" + tr.language + "]" : "",
        "(" +
          (tr.channels ? tr.channels + "ch" : "audio") +
          (tr.codec ? ", " + tr.codec : "") +
          ")",
      ].filter(Boolean);
      opt.textContent = parts.join(" ");
      select.append(opt);
    });
    if ([...select.options].some((o) => o.value === prev)) select.value = prev;
    $("trackHint").textContent = !tracks.length
      ? t("noTracksFound")
      : tracks.length === 1
        ? t("trackOneLoaded")
        : tracks.length + " " + t("tracksLoaded");
  } catch (err) {
    $("trackHint").textContent = "";
    errBox.textContent = err.message;
  } finally {
    btn.disabled = false;
  }
};

$("start").onclick = () => $("import").click();
$("import").onclick = () => {
  if (!ready || state.job.busy) return;
  const d = state.defaults || {};
  const j = state.judge || {};
  $("preset").value = d.preset || "short_clips";
  $("output_language").value = d.output_language === "pt" ? "pt" : "en";
  $("speech_language").value = d.language || "auto";
  $("fast_transcription").checked = Boolean(d.fast_transcription);
  resetAudioTracks();
  if (Number.isInteger(d.audio_track) && d.audio_track >= 0) {
    const opt = document.createElement("option");
    opt.value = String(d.audio_track);
    opt.textContent = "Track " + (d.audio_track + 1);
    $("audio_track").append(opt);
    $("audio_track").value = String(d.audio_track);
  }
  $("modules").innerHTML = MODULE_KEYS.map((k) => {
    const checked = k === "voice_isolation" ? d[k] !== false : Boolean(d[k]);
    return (
      '<label><input type="checkbox" id="opt-' +
      esc(k) +
      '" ' +
      (checked ? "checked" : "") +
      "><span><b>" +
      esc(t(k)) +
      "</b><small>" +
      esc(t(k + "Help")) +
      "</small></span></label>"
    );
  }).join("");
  $("opt-judge").onchange = syncAiSettingsState;
  const provider =
    j.provider && PROVIDER_DEFAULTS[j.provider] ? j.provider : "lmstudio";
  $("ai_provider").value = provider;
  $("ai_endpoint").value = j.endpoint || PROVIDER_DEFAULTS[provider].endpoint;
  $("ai_model").value = j.model || PROVIDER_DEFAULTS[provider].model;
  $("ai_api_key").value = "";
  $("ai_api_key").placeholder = t("aiKeyPlaceholder");
  $("ai_vision").checked = Boolean(j.vision);
  syncAiSettingsState();
  document.querySelector(".advanced").open = false;
  for (const k of ["top_n", "min_seconds", "max_seconds"]) $(k).value = d[k];
  $("setup").querySelector(".error").textContent = "";
  $("setup").showModal();
};

document.querySelectorAll("[data-pick]").forEach(
  (b) =>
    (b.onclick = async () => {
      try {
        b.disabled = true;
        const kind = b.dataset.pick;
        const result = await api("pick/" + kind, {});
        if (result.path) {
          $(kind === "chat" ? "chat" : "path").value = result.path;
          if (kind === "video") resetAudioTracks();
        }
      } catch (err) {
        $("setup").querySelector(".error").textContent = err.message;
      } finally {
        b.disabled = false;
      }
    }),
);

document
  .querySelectorAll(".close")
  .forEach((b) => (b.onclick = () => b.closest("dialog").close()));

$("setupform").onsubmit = async (e) => {
  e.preventDefault();
  try {
    const videoPath = $("path").value.trim().replace(/^"|"$/g, "");
    const chatPath = $("chat").value.trim().replace(/^"|"$/g, "");
    const data = {
      path: videoPath,
      chat: chatPath,
      preset: $("preset").value,
      output_language: $("output_language").value,
      speech_language: $("speech_language").value,
      fast_transcription: $("fast_transcription").checked,
      audio_track: Number($("audio_track").value),
    };
    for (const k of ["top_n", "min_seconds", "max_seconds"])
      data[k] = Number($(k).value);
    for (const k of MODULE_KEYS) data[k] = $("opt-" + k).checked;
    if (
      !data.audio &&
      !data.transcription &&
      !data.visual &&
      !data.facecam &&
      !chatPath
    ) {
      throw Error(t("signalError"));
    }
    if (data.max_seconds < data.min_seconds) throw Error(t("durationError"));
    const ai = {
      provider: $("ai_provider").value,
      endpoint: $("ai_endpoint").value.trim(),
      model: $("ai_model").value.trim(),
      vision: $("ai_vision").checked,
    };
    const apiKey = $("ai_api_key").value.trim();
    if (apiKey) ai.api_key = apiKey;
    data.ai = ai;
    await api("analyze", data);
    $("setup").close();
    notice("");
    await refresh();
  } catch (err) {
    $("setup").querySelector(".error").textContent = err.message;
  }
};

$("export").onclick = () => {
  $("summary").textContent = t("approved") + " · " + accepted();
  $("delivery").querySelector(".error").textContent = "";
  updateFormat();
  $("delivery").showModal();
};

$("deliveryform").onsubmit = async (e) => {
  e.preventDefault();
  try {
    const formats = [
      ...$("deliveryform").querySelectorAll("input:checked"),
    ].map((x) => x.value);
    if (!formats.length) throw Error(t("formatError"));
    await api("export", {
      project: project().project,
      run: project().run,
      formats,
      vertical: $("vertical").value === "1",
    });
    $("delivery").close();
    notice("");
    await refresh();
  } catch (err) {
    $("delivery").querySelector(".error").textContent = err.message;
  }
};

localize();
new ResizeObserver(waveform).observe($("wave"));
refresh().catch((e) => notice(e.message, { dismissible: true }));
let polling = false;
setInterval(async () => {
  if ((state.job.busy || !ready) && !polling) {
    polling = true;
    try {
      await refresh();
    } catch (e) {
      notice(e.message, { dismissible: true });
    } finally {
      polling = false;
    }
  }
}, 900);

function updateFormat() {
  $("vertical").disabled = !document.querySelector(
    '#delivery input[value="xml"]',
  ).checked;
}
$("deliveryform").addEventListener("change", updateFormat);
