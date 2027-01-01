const uploadForm = document.getElementById("upload-form");
const fileInput = document.getElementById("id_video");
const uploadButton = document.getElementById("upload-button");
const dropZone = document.getElementById("upload-area");
const fileError = document.getElementById("file-error");
const selectedFile = document.getElementById("selected-file");
const progressBlock = document.getElementById("upload-progress-block");
const uploadPercent = document.getElementById("upload-percent");
const progressBar = document.getElementById("upload-progressbar");
const progressFill = document.getElementById("upload-progress-fill");
const runButton = document.getElementById("run-button");
const statusRegion = document.getElementById("status-region");
const statusText = document.getElementById("status-text");
const errorRegion = document.getElementById("error-region");
const transcriptSection = document.getElementById("transcript-section");
const transcriptHeading = document.getElementById("transcript-heading");
const transcriptOutput = document.getElementById("transcript-output");
const copyButton = document.getElementById("copy-button");
const saveButton = document.getElementById("save-button");
const copyStatus = document.getElementById("copy-status");

const state = {
  file: null,
  downloadName: "transcript.txt",
  jobId: null,
  busy: false,
  lastAnnouncedMilestone: -1,
  lastStage: "",
  pollFailures: 0,
  audioContext: null,
  soundEnabled: runButton.dataset.soundEnabled === "true",
};

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function setStatus(message) {
  statusText.textContent = message;
}

function showMessage(element, message) {
  element.textContent = message;
  element.hidden = false;
}

function clearMessage(element) {
  element.textContent = "";
  element.hidden = true;
}

function setBusy(busy) {
  state.busy = busy;
  uploadButton.disabled = busy;
  runButton.disabled = busy || !state.file;
}

function validateSelectedFile(file) {
  const maxBytes = Number(uploadForm.dataset.maxBytes);
  const extensions = fileInput.accept.split(",");
  const name = file.name.toLowerCase();
  if (!extensions.some((extension) => name.endsWith(extension))) {
    return "Unsupported video format. Use MP4, MOV, WebM, AVI, WMV, FLV, MPEG or 3GP.";
  }
  if (file.size === 0) {
    return "The selected file is empty.";
  }
  if (file.size > maxBytes) {
    return `The file is too large. The maximum size is ${Math.floor(maxBytes / (1024 * 1024))} MB.`;
  }
  return null;
}

function handleFileSelection(file) {
  clearMessage(fileError);
  clearMessage(errorRegion);
  progressBlock.hidden = true;
  transcriptSection.hidden = true;
  state.file = null;

  const problem = validateSelectedFile(file);
  if (problem) {
    selectedFile.hidden = true;
    showMessage(fileError, problem);
    setStatus("No video selected.");
  } else {
    state.file = file;
    selectedFile.textContent = `Selected: ${file.name} (${formatBytes(file.size)})`;
    selectedFile.hidden = false;
    setStatus(`Selected ${file.name}.`);
  }
  // Allow choosing the same file again.
  fileInput.value = "";
  runButton.disabled = !state.file;
}

function updateUploadProgress(percent) {
  const value = Math.max(0, Math.min(100, percent));
  uploadPercent.textContent = `${value}%`;
  progressBar.setAttribute("aria-valuenow", String(value));
  progressFill.style.width = `${value}%`;
  const milestone = Math.floor(value / 25) * 25;
  if (milestone !== state.lastAnnouncedMilestone) {
    state.lastAnnouncedMilestone = milestone;
    setStatus(`Uploading video: ${milestone}%`);
  }
}

// Send the selected file to the local server and resolve with its upload id.
function uploadFile(file) {
  return new Promise((resolve, reject) => {
    const formData = new FormData();
    formData.append("csrfmiddlewaretoken", uploadForm.elements["csrfmiddlewaretoken"].value);
    formData.append("video", file);

    const request = new XMLHttpRequest();
    request.open("POST", uploadForm.action);
    request.timeout = 300000;
    request.upload.addEventListener("progress", (event) => {
      if (event.lengthComputable) {
        updateUploadProgress(Math.round((event.loaded / event.total) * 100));
      }
    });
    request.addEventListener("load", () => {
      let result = {};
      try {
        result = JSON.parse(request.responseText);
      } catch (error) {
        result = {};
      }
      if (request.status >= 200 && request.status < 300 && result.upload_id) {
        resolve(result.upload_id);
      } else {
        reject(new Error(result.error || `Upload failed (HTTP ${request.status}).`));
      }
    });
    request.addEventListener("error", () => {
      reject(new Error("Upload interrupted. Check that the server is still running."));
    });
    request.addEventListener("timeout", () => {
      reject(new Error("Upload timed out. Try again."));
    });
    request.send(formData);
  });
}

function unlockAudio() {
  if (!state.soundEnabled) return;
  const AudioContextClass = window.AudioContext || window.webkitAudioContext;
  if (!AudioContextClass) return;
  try {
    state.audioContext = new AudioContextClass();
    if (state.audioContext.state === "suspended") {
      state.audioContext.resume().catch(() => {
        state.audioContext = null;
      });
    }
  } catch (error) {
    state.audioContext = null;
  }
}

function playCompletionTone() {
  const context = state.audioContext;
  if (!context || context.state !== "running") return;
  try {
    const now = context.currentTime;
    [660, 880].forEach((frequency, index) => {
      const start = now + index * 0.16;
      const oscillator = context.createOscillator();
      const gain = context.createGain();
      oscillator.type = "sine";
      oscillator.frequency.value = frequency;
      gain.gain.setValueAtTime(0.0001, start);
      gain.gain.exponentialRampToValueAtTime(0.08, start + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, start + 0.14);
      oscillator.connect(gain);
      gain.connect(context.destination);
      oscillator.start(start);
      oscillator.stop(start + 0.15);
    });
  } catch (error) {
    state.audioContext = null;
  }
}

function completeProcessing(data) {
  state.jobId = null;
  state.lastStage = "";
  setBusy(false);
  setStatus("Transcript ready.");
  state.downloadName = data.download_name || "transcript.txt";
  transcriptOutput.textContent = data.transcript || "";
  clearMessage(copyStatus);
  transcriptSection.hidden = false;
  transcriptHeading.focus();
  playCompletionTone();
}

function failProcessing(message) {
  state.jobId = null;
  state.lastStage = "";
  setBusy(false);
  progressBlock.hidden = true;
  transcriptSection.hidden = true;
  setStatus("Processing failed.");
  showMessage(errorRegion, message || "Processing failed. Please try again.");
  errorRegion.focus();
}

function pollStatus() {
  if (!state.jobId) return;
  fetch(`/status/${encodeURIComponent(state.jobId)}/`, { cache: "no-store" })
    .then((response) => {
      if (!response.ok) throw new Error("Status request failed");
      return response.json();
    })
    .then((data) => {
      state.pollFailures = 0;
      if (data.status === "running") {
        if (data.message && data.message !== state.lastStage) {
          state.lastStage = data.message;
          setStatus(data.message);
        }
        window.setTimeout(pollStatus, 1000);
      } else if (data.status === "completed") {
        completeProcessing(data);
      } else if (data.status === "failed") {
        failProcessing(data.message);
      } else {
        failProcessing("The processing job ended in an unknown state.");
      }
    })
    .catch(() => {
      state.pollFailures += 1;
      if (state.pollFailures >= 5) {
        failProcessing("Lost contact with the local server while processing. Try again.");
        return;
      }
      window.setTimeout(pollStatus, 1500 * state.pollFailures);
    });
}

async function startRun() {
  if (state.busy) return;
  clearMessage(fileError);
  clearMessage(errorRegion);

  if (!state.file) {
    showMessage(fileError, "Upload a video first.");
    return;
  }

  state.pollFailures = 0;
  state.lastAnnouncedMilestone = -1;
  transcriptSection.hidden = true;
  setBusy(true);
  progressBlock.hidden = false;
  updateUploadProgress(0);
  statusRegion.focus();
  unlockAudio();

  let uploadId;
  try {
    uploadId = await uploadFile(state.file);
  } catch (error) {
    failProcessing(error.message);
    return;
  }
  progressBlock.hidden = true;
  state.lastStage = "Preparing video";
  setStatus(state.lastStage);

  fetch("/run/", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": uploadForm.elements["csrfmiddlewaretoken"].value,
    },
    credentials: "same-origin",
    body: JSON.stringify({ upload_id: uploadId }),
  })
    .then((response) => {
      return response.json().then((data) => ({ ok: response.ok, data }));
    })
    .then((result) => {
      if (!result.ok || !result.data.job_id) {
        failProcessing(result.data.error || "Could not start processing.");
        return;
      }
      state.jobId = result.data.job_id;
      pollStatus();
    })
    .catch(() => {
      failProcessing("Could not reach the local server. Try again.");
    });
}

function copyTranscript() {
  const text = transcriptOutput.textContent;
  const finish = (ok) => {
    copyStatus.textContent = ok
      ? "Transcript copied to clipboard."
      : "Could not copy the transcript. Select the text and copy it manually.";
  };

  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard
      .writeText(text)
      .then(() => finish(true))
      .catch(() => finish(fallbackCopy(text)));
    return;
  }
  finish(fallbackCopy(text));
}

function fallbackCopy(text) {
  const helper = document.createElement("textarea");
  helper.value = text;
  helper.setAttribute("readonly", "");
  helper.style.position = "fixed";
  helper.style.left = "-9999px";
  document.body.appendChild(helper);
  helper.select();
  let copied = false;
  try {
    copied = document.execCommand("copy");
  } catch (error) {
    copied = false;
  }
  helper.remove();
  return copied;
}

function saveTranscript() {
  const filename = state.downloadName;
  const blob = new Blob([transcriptOutput.textContent], {
    type: "text/plain;charset=utf-8",
  });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  copyStatus.textContent = `Transcript saved as ${filename}.`;
}

function isEditable(target) {
  if (!target) return false;
  if (target.isContentEditable) return true;
  if (["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName)) return true;
  return Boolean(target.closest && target.closest('[contenteditable="true"]'));
}

uploadForm.addEventListener("submit", (event) => {
  event.preventDefault();
});

uploadButton.addEventListener("click", () => fileInput.click());

fileInput.addEventListener("change", () => {
  if (fileInput.files[0]) handleFileSelection(fileInput.files[0]);
});

dropZone.addEventListener("dragover", (event) => {
  event.preventDefault();
  if (!state.busy) dropZone.classList.add("dragover");
});

dropZone.addEventListener("dragleave", () => {
  dropZone.classList.remove("dragover");
});

dropZone.addEventListener("drop", (event) => {
  event.preventDefault();
  dropZone.classList.remove("dragover");
  if (state.busy || !event.dataTransfer || !event.dataTransfer.files[0]) return;
  handleFileSelection(event.dataTransfer.files[0]);
});

runButton.addEventListener("click", startRun);
copyButton.addEventListener("click", copyTranscript);
saveButton.addEventListener("click", saveTranscript);

document.addEventListener("keydown", (event) => {
  if (
    event.key !== "Enter" ||
    !event.ctrlKey ||
    event.altKey ||
    event.shiftKey ||
    event.metaKey ||
    isEditable(event.target)
  ) {
    return;
  }
  event.preventDefault();
  startRun();
});
