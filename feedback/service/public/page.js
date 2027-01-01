// @ts-check
// The app passes its text after the "#", which browsers never send to a server. This page reads it
// here, and nothing leaves the computer before "Send".

const find = (/** @type {string} */ id) => /** @type {HTMLElement} */ (document.getElementById(id))
const form = /** @type {HTMLFormElement} */ (find('form'))
const message = /** @type {HTMLTextAreaElement} */ (find('message'))
const version = /** @type {HTMLInputElement} */ (find('version'))
const send = /** @type {HTMLButtonElement} */ (find('send'))
const say = (/** @type {string} */ text) => (find('status').textContent = text)
const showLength = () => (find('length').textContent = String(message.value.length))

let token = ''
/** @type {string | undefined} */
let widget
let sending = false

function refresh() {
  send.disabled = sending || !token
}

function fillIn() {
  const given = new URLSearchParams(location.hash.slice(1))
  for (const choice of form.querySelectorAll('input[type=radio]')) {
    if (choice instanceof HTMLInputElement && choice.value === given.get('type')) choice.checked = true
  }
  message.value = (given.get('message') ?? '').slice(0, 2000)
  const number = given.get('version') ?? ''
  if (/^[0-9A-Za-z.+-]{1,20}$/.test(number)) version.value = number
  // The text should not stay in the address bar and in the history.
  history.replaceState(null, '', location.pathname)
}

/** @param {string} sitekey */
function loadCheck(sitekey) {
  const script = document.createElement('script')
  script.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit'
  script.onerror = () => say('The check against bots could not be loaded. Please try again later or use GitHub.')
  script.onload = () => {
    const turnstile = /** @type {any} */ (window).turnstile
    widget = turnstile.render('#check', {
      sitekey,
      action: 'feedback',
      callback: (/** @type {string} */ value) => {
        token = value
        refresh()
      },
      'expired-callback': () => {
        token = ''
        refresh()
      },
      'error-callback': () => {
        token = ''
        refresh()
        say('The check against bots did not work. Please reload the page or use GitHub.')
      },
    })
  }
  document.head.append(script)
}

form.addEventListener('submit', async (event) => {
  event.preventDefault()
  if (!message.value.trim()) return say('Write a message first.')
  sending = true
  refresh()
  say('Sending…')
  try {
    const response = await fetch('/api/messages', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        type: new FormData(form).get('type'),
        message: message.value,
        version: version.value.trim(),
        token,
      }),
    })
    const { message: text } = await response.json()
    if (response.ok) {
      message.value = ''
      showLength()
      form.hidden = true
    }
    say(text)
  } catch {
    say('This did not work. Your message is still here, so you can try it again.')
  }
  // A token works only once.
  token = ''
  sending = false
  refresh()
  if (!form.hidden) /** @type {any} */ (window).turnstile.reset(widget)
})
message.addEventListener('input', showLength)

fillIn()
showLength()
try {
  const settings = await (await fetch('/api/settings')).json()
  if (settings.open) {
    form.hidden = false
    loadCheck(settings.sitekey)
  } else {
    find('closed').hidden = false
  }
} catch {
  find('closed').hidden = false
}
