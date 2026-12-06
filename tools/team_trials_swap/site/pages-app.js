const folderInput = document.getElementById("trial-folder");
const candidateInput = document.getElementById("candidate-files");
const runnerSelect = document.getElementById("runner-select");
const runButton = document.getElementById("run-button");
const trialStatus = document.getElementById("import-status");
const summaryBox = document.getElementById("import-summary");
const warningBox = document.getElementById("mapping-warning");
const runnerDetails = document.getElementById("runner-details");
const candidateList = document.getElementById("candidate-list");
const jobStatus = document.getElementById("job-status");
const jobMessage = document.getElementById("job-message");
const progressBar = document.getElementById("job-progress");
const progressValue = document.getElementById("progress-value");
const resultsPanel = document.getElementById("results-panel");
const scenarioResults = document.getElementById("scenario-results");

const worker = new Worker("./worker.js");
let requestSequence = 0;
const pendingRequests = new Map();
let trialFiles = [];
let roster = [];
let candidateFiles = [];
let previewReady = false;
let running = false;
let characterData = {};
let characterDataError = false;
const characterDataReady = fetch(new URL("./character_data.json", import.meta.url))
  .then((response) => {
    if (!response.ok) throw new Error(`Character lookup failed (${response.status})`);
    return response.json();
  })
  .then((data) => { characterData = data; })
  .catch((error) => {
    characterDataError = true;
    console.error(error);
  });

function show(element, visible) {
  element.classList.toggle("hidden", !visible);
}

function textElement(tag, text, className) {
  const element = document.createElement(tag);
  element.textContent = text;
  if (className) element.className = className;
  return element;
}

function racerIdentity(charaId, outfitId) {
  const character = characterData[String(charaId)];
  const outfitName = character?.outfits?.[String(outfitId)];
  return {
    label: character
      ? `${character.name} · ${outfitName || `outfit ${outfitId}`}`
      : `Chara ${charaId} · outfit ${outfitId}`,
    imageUrl: outfitName
      ? `https://umamusumedb.com/img/characters/${Number(outfitId)}.webp`
      : null,
  };
}

function candidateIdentity(candidate) {
  const outfitId = Number(candidate?.outfitId);
  if (!Number.isInteger(outfitId) || outfitId <= 0) return null;
  return racerIdentity(Math.floor(outfitId / 100), outfitId);
}

function portrait(identity, size = "regular") {
  if (!identity?.imageUrl) return null;
  const image = document.createElement("img");
  image.className = `racer-portrait ${size}`;
  image.src = identity.imageUrl;
  image.alt = `${identity.label} portrait`;
  image.loading = "lazy";
  image.referrerPolicy = "no-referrer";
  image.addEventListener("error", () => image.remove(), { once: true });
  return image;
}

function showCharacterDataWarning() {
  const warning = document.getElementById("character-warning");
  warning.textContent = characterDataError
    ? "Character lookup is unavailable; numeric IDs are shown instead."
    : "";
  show(warning, characterDataError);
}

function requestWorker(type, values) {
  const requestId = ++requestSequence;
  return new Promise((resolve, reject) => {
    pendingRequests.set(requestId, { resolve, reject });
    worker.postMessage({ requestId, type, ...values });
  });
}

worker.addEventListener("message", ({ data }) => {
  const { requestId, type } = data;
  if (type === "status") {
    trialStatus.textContent = data.message;
    jobMessage.textContent = data.message;
    return;
  }
  if (type === "progress") {
    const total = Number(data.total || 0);
    const completed = Number(data.completed || 0);
    progressBar.max = Math.max(total, 1);
    progressBar.value = completed;
    progressValue.textContent = `${total ? Math.floor(completed / total * 100) : 0}%`;
    jobMessage.textContent = `Simulating race ${completed} of ${total}`;
    return;
  }
  const pending = pendingRequests.get(requestId);
  if (!pending) return;
  if (type === "error") {
    pendingRequests.delete(requestId);
    pending.reject(new Error(data.error || "Browser simulation failed"));
  } else if (type === "preview") {
    pendingRequests.delete(requestId);
    pending.resolve(data.preview);
  } else if (type === "complete") {
    pendingRequests.delete(requestId);
    pending.resolve(data.result);
  }
});

worker.addEventListener("error", (event) => {
  for (const pending of pendingRequests.values()) {
    pending.reject(new Error(event.message || "Browser simulation worker failed"));
  }
  pendingRequests.clear();
});

function updateRunButton() {
  runButton.disabled = running || !previewReady || !runnerSelect.value ||
    candidateFiles.length === 0 || candidateFiles.length > 10;
}

function renderRoster(rows) {
  roster = rows;
  runnerSelect.replaceChildren();
  const placeholder = document.createElement("option");
  placeholder.value = "";
  placeholder.textContent = "Select one of your 15 runners";
  runnerSelect.append(placeholder);

  const groups = new Map();
  for (const row of rows) {
    if (!groups.has(row.category)) {
      const group = document.createElement("optgroup");
      group.label = row.category;
      groups.set(row.category, group);
      runnerSelect.append(group);
    }
    const option = document.createElement("option");
    option.value = row.runnerKey;
    option.textContent = `Runner ${row.teamMemberId} · ${racerIdentity(row.charaId, row.raceDressId).label}`;
    groups.get(row.category).append(option);
  }
  runnerSelect.disabled = rows.length === 0;
}

function renderRunnerDetails() {
  runnerDetails.replaceChildren();
  const row = roster.find((item) => item.runnerKey === runnerSelect.value);
  show(runnerDetails, Boolean(row));
  if (!row) {
    updateRunButton();
    return;
  }
  const identity = racerIdentity(row.charaId, row.raceDressId);
  const identityCard = document.createElement("div");
  identityCard.className = "racer-identity";
  const identityPortrait = portrait(identity);
  if (identityPortrait) identityCard.append(identityPortrait);
  identityCard.append(textElement("strong", identity.label));
  runnerDetails.append(identityCard);
  runnerDetails.append(
    textElement("span", row.category, "stat-chip"),
    textElement("span", `Race ${row.raceInstanceId}`, "stat-chip"),
    textElement("span", row.strategy, "stat-chip"),
  );
  for (const [stat, value] of Object.entries(row.stats)) {
    runnerDetails.append(textElement("span", `${stat} ${value}`, "stat-chip"));
  }
  updateRunButton();
}

function renderCandidates() {
  candidateList.replaceChildren();
  if (candidateFiles.length === 0) {
    candidateList.append(textElement("div", "No replacement builds selected.", "inline-status"));
  } else {
    for (const candidate of candidateFiles) {
      const row = document.createElement("div");
      row.className = "candidate-row";
      const identity = candidateIdentity(candidate.data);
      const identityCard = document.createElement("div");
      identityCard.className = "racer-identity compact";
      const identityPortrait = portrait(identity, "small");
      if (identityPortrait) identityCard.append(identityPortrait);
      const details = document.createElement("div");
      details.append(
        textElement("strong", identity?.label || candidate.name),
        textElement("small", `${candidate.name} · ${candidate.data.skills?.length || 0} skills`),
      );
      identityCard.append(details);
      row.append(identityCard);
      candidateList.append(row);
    }
    candidateList.append(textElement("div", `${candidateFiles.length} of 10 builds selected`, "candidate-count"));
  }
  updateRunButton();
}

async function readJsonFiles(files, label) {
  const jsonFiles = [...files].filter((file) => file.name.toLowerCase().endsWith(".json"));
  if (jsonFiles.length === 0) throw new Error(`No JSON files found ${label}`);
  const parsed = [];
  for (const file of jsonFiles) {
    try {
      parsed.push({
        name: file.webkitRelativePath || file.name,
        lastModified: file.lastModified,
        data: JSON.parse(await file.text()),
      });
    } catch (error) {
      throw new Error(`${file.name}: ${error.message}`);
    }
  }
  return parsed;
}

async function importFolder() {
  previewReady = false;
  trialFiles = [];
  summaryBox.replaceChildren();
  show(summaryBox, false);
  show(warningBox, false);
  runnerSelect.disabled = true;
  renderRoster([]);
  trialStatus.textContent = "Reading Team Trials files...";
  updateRunButton();
  try {
    await characterDataReady;
    showCharacterDataWarning();
    const parsed = await readJsonFiles(folderInput.files, "in this folder");
    trialFiles = parsed.filter((file) =>
      Array.isArray(file.data?.race_start_params_array) &&
      Array.isArray(file.data?.race_result_array)
    );
    if (trialFiles.length === 0) {
      throw new Error("No Team Trials files with race_start_params_array and race_result_array were found.");
    }
    const preview = await requestWorker("preview", { files: trialFiles });
    renderRoster(preview.roster);
    const chips = [
      `${preview.files} match files`,
      `${preview.latestRaces} races in newest match`,
      `Newest: ${preview.latestFile}`,
    ];
    for (const value of chips) summaryBox.append(textElement("span", value, "summary-chip"));
    show(summaryBox, true);
    if (preview.unknownRaceIds.length) {
      warningBox.textContent = `Course mapping is missing for: ${preview.unknownRaceIds.join(", ")}. A run will fail only if one is in the selected runner's history.`;
      show(warningBox, true);
    }
    trialStatus.textContent = `${trialFiles.length} valid Team Trials file(s) loaded in this browser.`;
    previewReady = true;
    renderRunnerDetails();
  } catch (error) {
    trialFiles = [];
    roster = [];
    trialStatus.textContent = error.message;
    previewReady = false;
    updateRunButton();
  }
}

async function importCandidates() {
  try {
    await characterDataReady;
    showCharacterDataWarning();
    const parsed = await readJsonFiles(candidateInput.files, "for replacement builds");
    if (parsed.length > 10) throw new Error("Select no more than 10 replacement builds.");
    candidateFiles = parsed.map((item) => ({
      name: item.name.split(/[\\/]/).pop(),
      data: item.data,
    }));
    renderCandidates();
  } catch (error) {
    candidateFiles = [];
    renderCandidates();
    trialStatus.textContent = error.message;
  }
}

function metricRow(label, data) {
  const row = document.createElement("tr");
  row.append(textElement("th", label));
  row.append(textElement("td", Number(data.mean).toLocaleString()));
  row.append(textElement("td", Number(data.median).toLocaleString()));
  row.append(textElement("td", Number(data.top5Mean).toLocaleString()));
  return row;
}

function renderResults(result) {
  scenarioResults.replaceChildren();
  const selectedRunner = roster.find((item) => item.runnerKey === runnerSelect.value);
  const selectedIdentity = selectedRunner
    ? racerIdentity(selectedRunner.charaId, selectedRunner.raceDressId)
    : null;
  const categoryRunners = roster
    .filter((item) => item.category === result.category)
    .sort((left, right) => left.teamMemberId - right.teamMemberId);
  document.getElementById("results-subtitle").textContent =
    `${result.samples.toLocaleString()} samples · ${result.category} · ${result.matchingFiles.length} matching match file(s)`;
  for (const scenario of result.scenarios) {
    const card = document.createElement("article");
    card.className = "scenario-card";
    const header = document.createElement("div");
    header.className = "scenario-header";
    const candidate = candidateFiles.find((item) =>
      item.name.replace(/\.json$/i, "") === scenario.name
    );
    const identity = scenario.kind === "original"
      ? selectedIdentity
      : candidateIdentity(candidate?.data);
    const heading = document.createElement("div");
    heading.className = "scenario-identity";
    const headingPortrait = portrait(identity, "small");
    if (headingPortrait) heading.append(headingPortrait);
    const scenarioName = scenario.kind === "original"
      ? `Original · ${identity?.label || scenario.name}`
      : identity
        ? `${identity.label} · ${scenario.name}`
        : scenario.name;
    heading.append(textElement("h3", scenarioName));
    header.append(
      heading,
      textElement("span", scenario.kind === "original" ? "Baseline" : "Swap-in", "scenario-tag"),
    );
    const table = document.createElement("table");
    table.className = "metric-table";
    const head = document.createElement("thead");
    const headings = document.createElement("tr");
    for (const label of ["Measure", "Mean", "Median", "Mean of best 5%"]) {
      headings.append(textElement("th", label));
    }
    head.append(headings);
    const body = document.createElement("tbody");
    body.append(
      metricRow("Total team points · all 5 races", scenario.totalPoints),
      metricRow(`${result.category} category points`, scenario.categoryPoints),
      metricRow(`${selectedIdentity?.label || "Selected runner"} points`, scenario.runnerPoints),
    );
    table.append(head, body);
    const baseSection = document.createElement("div");
    baseSection.className = "base-section";
    baseSection.append(textElement("h4", `Mean base scores · ${result.category} team (before ace multiplier)`));
    const baseRow = document.createElement("div");
    baseRow.className = "base-row";
    scenario.baseScores.forEach((runner, index) => {
      const baseRunner = categoryRunners[index];
      const baseIdentity = baseRunner
        ? racerIdentity(baseRunner.charaId, baseRunner.raceDressId)
        : { label: runner.name };
      const chip = document.createElement("span");
      chip.className = "base-chip";
      const basePortrait = portrait(baseIdentity, "tiny");
      if (basePortrait) chip.append(basePortrait);
      chip.append(textElement("span", `${baseIdentity.label}: ${Number(runner.mean).toLocaleString()}`));
      baseRow.append(chip);
    });
    baseSection.append(baseRow);
    card.append(header, table, baseSection);
    scenarioResults.append(card);
  }
  const allocation = result.fileAllocations
    .map((row) => `${row.file}: ${row.samples}`)
    .join(" · ");
  document.getElementById("result-footnote").textContent =
    `Seed base ${result.seedBase}. Seeds per file: ${allocation}. Base scores are unmultiplied; the ace bonus is assigned to the highest-base-score runner in each simulated category. Omitted scoring: ${result.unsupportedScoring.join("; ")}.`;
  show(resultsPanel, true);
}

async function runComparison() {
  if (!previewReady || running) return;
  running = true;
  show(resultsPanel, false);
  show(jobStatus, true);
  progressBar.value = 0;
  progressValue.textContent = "0%";
  jobMessage.textContent = "Preparing simulations...";
  updateRunButton();
  try {
    const input = {
      selectedRunnerKey: runnerSelect.value,
      candidates: candidateFiles,
      samples: Number(document.getElementById("sample-count").value),
    };
    const seedValue = document.getElementById("seed-base").value;
    if (seedValue !== "") input.seedBase = Number(seedValue);
    renderResults(await requestWorker("run", { input }));
    jobMessage.textContent = "Comparison complete.";
  } catch (error) {
    jobMessage.textContent = error.message;
  } finally {
    running = false;
    updateRunButton();
  }
}

folderInput.addEventListener("change", importFolder);
candidateInput.addEventListener("change", importCandidates);
runnerSelect.addEventListener("change", renderRunnerDetails);
runButton.addEventListener("click", runComparison);
