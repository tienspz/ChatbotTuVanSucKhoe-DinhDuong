import { spawn } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const scriptDir = path.dirname(fileURLToPath(import.meta.url));
const frontendDir = path.resolve(scriptDir, '..');
const projectDir = path.resolve(frontendDir, '..');
const ollamaUrl = getOllamaUrl();
const llmProvider = getLlmProvider();
const expectedAppName = readConfigValue('APP_NAME') || 'VLU Health & Nutrition Advisory Chatbot';
const expectedConversationStorageContract = 'cwd-independent-v1';
const pythonPath = path.join(
  projectDir,
  '.venv',
  process.platform === 'win32' ? 'Scripts' : 'bin',
  process.platform === 'win32' ? 'python.exe' : 'python',
);

let ollama;
let backend;
let vite;
let ownsBackend = false;
let shuttingDown = false;

function readConfigValue(name) {
  const environmentValue = process.env[name]?.trim();
  if (environmentValue) return environmentValue;
  const envPath = path.join(projectDir, '.env');
  if (!existsSync(envPath)) return null;
  const pattern = new RegExp(`^\\s*${name}\\s*=\\s*(.*?)\\s*$`, 'i');
  const value = readFileSync(envPath, 'utf8')
    .split(/\r?\n/)
    .map((entry) => entry.match(pattern)?.[1])
    .find((entry) => entry !== undefined);
  return value?.replace(/^(["'])(.*)\1$/, '$2').trim() || null;
}

function getOllamaUrl() {
  return (readConfigValue('OLLAMA_BASE_URL') || 'http://127.0.0.1:11434')
    .replace(/\/+$/, '');
}

function getLlmProvider() {
  return (readConfigValue('LLM_PROVIDER') || 'ollama').toLowerCase();
}

async function ollamaIsReady() {
  try {
    const response = await fetch(`${ollamaUrl}/api/tags`, {
      signal: AbortSignal.timeout(1000),
    });
    return response.ok;
  } catch {
    return false;
  }
}

async function backendIsReady() {
  let response;
  try {
    response = await fetch('http://127.0.0.1:8000/health', {
      signal: AbortSignal.timeout(1000),
    });
  } catch {
    return false;
  }
  if (!response.ok) {
    throw new Error(
      'Cổng 8000 đang được backend khác hoặc phiên bản cũ sử dụng. ' +
      'Hãy dừng backend cũ rồi chạy lại npm run dev.',
    );
  }

  let health;
  try {
    health = await response.json();
  } catch {
    throw new Error(
      'Backend trên cổng 8000 không tương thích. ' +
      'Hãy dừng backend cũ rồi chạy lại npm run dev.',
    );
  }
  if (health.status !== 'ok' ||
      health.service !== expectedAppName ||
      health.conversation_storage_contract !== expectedConversationStorageContract) {
    throw new Error(
      'Cổng 8000 đang được backend khác hoặc phiên bản cũ sử dụng. ' +
      'Hãy dừng backend cũ rồi chạy lại npm run dev.',
    );
  }
  return true;
}

function shutdown(code) {
  if (shuttingDown) return;
  shuttingDown = true;
  process.exitCode = code;
  ollama?.kill();
  if (ownsBackend) backend?.kill();
  vite?.kill();
}

async function ensureOllama() {
  if (await ollamaIsReady()) {
    console.log(`Đã kết nối Ollama tại ${ollamaUrl}.`);
    return;
  }

  console.log(`Ollama chưa phản hồi tại ${ollamaUrl}; đang khởi động ollama serve...`);
  ollama = spawn(process.env.OLLAMA_EXECUTABLE || 'ollama', ['serve'], {
    cwd: projectDir,
    stdio: 'inherit',
    windowsHide: true,
  });

  let startupError;
  let exitCode;
  ollama.on('error', (error) => { startupError = error; });
  ollama.on('exit', (code) => { exitCode = code ?? 1; });

  for (let attempt = 0; attempt < 30; attempt += 1) {
    if (startupError) {
      throw new Error(`Không thể chạy Ollama: ${startupError.message}`);
    }
    if (exitCode !== undefined) {
      throw new Error(`ollama serve đã dừng (exit code ${exitCode}).`);
    }
    if (await ollamaIsReady()) {
      console.log(`Đã kết nối Ollama tại ${ollamaUrl}.`);
      return;
    }
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
  throw new Error(`Ollama không sẵn sàng tại ${ollamaUrl} sau 30 giây.`);
}

async function startBackendAndFrontend() {
  if (await backendIsReady()) {
    console.log(
      'Đã kết nối backend đang chạy tại http://127.0.0.1:8000; ' +
      'không khởi động bản thứ hai.',
    );
  } else {
    if (!existsSync(pythonPath)) {
      throw new Error(
        `Không tìm thấy Python trong virtualenv: ${pythonPath}\n` +
        'Hãy tạo virtualenv và cài dependencies backend trước khi chạy npm run dev.',
      );
    }

    backend = spawn(pythonPath, [
      '-m', 'uvicorn', 'app.main:app', '--app-dir', 'backend',
      '--host', '127.0.0.1', '--port', '8000',
    ], { cwd: projectDir, stdio: 'inherit', windowsHide: true });
    ownsBackend = true;

    backend.on('error', (error) => {
      console.error('Không thể khởi động backend:', error.message);
      shutdown(1);
    });
    backend.on('exit', (code) => {
      if (!shuttingDown) {
        console.error(`Backend đã dừng${code === null ? '' : ` (exit code ${code})`}.`);
        shutdown(code || 1);
      }
    });
  }

  vite = spawn(process.execPath, [
    path.join(frontendDir, 'node_modules', 'vite', 'bin', 'vite.js'),
    '--host', '127.0.0.1', '--port', '5173', '--strictPort',
    ...process.argv.slice(2),
  ], { cwd: frontendDir, stdio: 'inherit', windowsHide: true });

  vite.on('error', (error) => {
    console.error('Không thể khởi động Vite:', error.message);
    shutdown(1);
  });
  vite.on('exit', (code) => {
    if (!shuttingDown) shutdown(code || 0);
  });
  ollama?.on('exit', (code) => {
    if (!shuttingDown) {
      console.error(`Ollama đã dừng${code === null ? '' : ` (exit code ${code})`}.`);
      shutdown(code || 1);
    }
  });
}

process.on('SIGINT', () => shutdown(0));
process.on('SIGTERM', () => shutdown(0));

try {
  if (llmProvider === 'gemini') {
    console.log('Gemini is configured; skipping Ollama startup.');
  } else {
    await ensureOllama();
  }
  await startBackendAndFrontend();
} catch (error) {
  console.error(error.message);
  shutdown(1);
}
