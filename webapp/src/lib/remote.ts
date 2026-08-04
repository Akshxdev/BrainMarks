// Remote / read-only detection for the mobile companion (P2-I2).
// A session is "read-only" when it's served from a non-localhost host (remote
// device) — destructive actions are gated so a phone can only read/search/chat.

const LOCAL_HOSTS = ["localhost", "127.0.0.1", "::1", "0.0.0.0"]

export function isRemoteHost(): boolean {
  const host = window.location.hostname || ""
  return !LOCAL_HOSTS.includes(host.toLowerCase())
}

export function isReadOnly(): boolean {
  if (isRemoteHost()) return true
  return localStorage.getItem("brainmarks.readOnly") === "1"
}

export function setReadOnly(v: boolean) {
  if (v) localStorage.setItem("brainmarks.readOnly", "1")
  else localStorage.removeItem("brainmarks.readOnly")
}
