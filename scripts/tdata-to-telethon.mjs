import { convertFromTdata, convertToTelethonSession } from '@mtcute/convert'

function normalizeError(error, hasPasscode) {
  const raw = error instanceof Error ? (error.stack || error.message) : String(error)
  const text = String(raw).trim()
  const lower = text.toLowerCase()

  const passcodeRelated =
    lower.includes('passcode') ||
    lower.includes('password') ||
    (lower.includes('local key') && (lower.includes('decrypt') || lower.includes('invalid')))

  if (hasPasscode && passcodeRelated) {
    return 'Неверный Local Passcode Telegram Desktop.'
  }

  if (!hasPasscode && passcodeRelated) {
    return 'Для этого tdata включён Local Passcode. Повторите команду с --passcode.'
  }

  return text
}

async function main() {
  const [, , tdataPath, passcode] = process.argv
  if (!tdataPath) {
    console.error('Usage: node scripts/tdata-to-telethon.mjs <tdata-path> [passcode]')
    process.exit(2)
  }

  const session = await convertFromTdata({
    path: tdataPath,
    passcode,
    ignoreVersion: true,
  })

  process.stdout.write(convertToTelethonSession(session))
}

main().catch((error) => {
  console.error(normalizeError(error, Boolean(process.argv[3])))
  process.exit(1)
})
