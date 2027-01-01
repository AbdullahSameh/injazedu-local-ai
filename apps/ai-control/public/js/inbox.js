/*
 * The inbox in the browser (CM-M3; specs/024-cm-m3-unified-inbox/contracts/news-and-load.md J, inbox-page.md M2).
 *
 * It asks "anything new?" and has the list drawn again when a mark changed. It holds no rule: what somebody may see or do, who has a
 * conversation and since when a customer waits all come from the server. Served as it is, without a build step (D-CM-101).
 */
(() => {
    const ASK = 4_000
    const ASK_HIDDEN = 30_000
    const ASK_AFTER_ERRORS = [4_000, 8_000, 16_000, 30_000]
    const DRAW_AT_MOST = 10_000
    const DRAW_AT_LEAST = 60_000
    const TICK = 15_000
    /** Signed out, the session has ended, or the permission or the organisation is gone. */
    const OVER = [401, 403, 404, 419]

    const start = () => {
        const page = document.querySelector('[data-inbox]')
        if (!page) {
            return
        }
        const head = page.querySelector('[data-news]')
        const [count, stale, ended] = ['[data-new]', '[data-stale]', '[data-ended]'].map((part) => head.querySelector(part))
        const wire = window.Livewire.find(page.closest('[wire\\:id]').getAttribute('wire:id'))
        const title = document.title.replace(/\s+/g, ' ').trim()
        const ahead = Number(head.dataset.now) - Date.now()

        let timer = null
        let errors = 0
        let isOver = false
        let isAsking = false
        let askAgain = false
        let isDrawing = false
        let drawnMark = head.dataset.list
        let newestMark = drawnMark
        let drawnAt = Date.now()

        // J7: the number, and the clocks. They count from the times of the server, also where the computer's clock is wrong.
        const show = (fresh) => {
            count.textContent = fresh > 0 ? count.dataset.words.replace(':count', fresh) : ''
            document.title = fresh > 0 ? `(${fresh}) ${title}` : title
        }
        const inWords = (seconds) => {
            const minutes = Math.max(1, Math.floor(seconds / 60))
            const [amount, unit] = minutes < 60 ? [minutes, 'minute'] : minutes < 48 * 60 ? [Math.floor(minutes / 60), 'hour'] : [Math.floor(minutes / 1440), 'day']
            const locale = head.dataset.locale
            const unitDisplay = locale === 'ar' ? 'long' : 'short'

            return new Intl.NumberFormat(`${locale}-u-nu-latn`, { style: 'unit', unit, unitDisplay }).format(amount)
        }
        const tick = () => {
            for (const clock of page.querySelectorAll('[data-waits]')) {
                const words = clock.dataset.waits.replace(':time', inWords((Date.now() + ahead - Date.parse(clock.dateTime)) / 1_000))
                if (clock.textContent !== words) {
                    clock.textContent = words
                }
            }
        }

        // J6
        const end = () => {
            isOver = true
            clearTimeout(timer)
            stale.hidden = true
            ended.hidden = false
        }
        const endsWith = (response) => response.type === 'opaqueredirect' || OVER.includes(response.status)

        // J3, J4: only what changed on the server is changed on the page. Whoever stood on a row stands on it afterwards.
        const draw = async () => {
            const since = Date.now() - drawnAt
            const isDue = (newestMark !== drawnMark && since >= DRAW_AT_MOST) || since >= DRAW_AT_LEAST
            if (isDrawing || document.hidden || !isDue) {
                return
            }
            const mark = newestMark
            const row = document.activeElement?.dataset?.row
            isDrawing = true
            drawnAt = Date.now()
            try {
                // A press of the person may take the place of this drawing, and then it never ends.
                await Promise.race([wire.$refresh(), new Promise((_, refuse) => setTimeout(refuse, 20_000))])
                drawnMark = mark
            } catch {
                // It is still due, and is tried again.
            }
            isDrawing = false
            if (row && document.activeElement === document.body) {
                page.querySelector(`[data-row="${row}"]`)?.focus({ preventScroll: true })
            }
        }

        // J1, J2, J5
        const plan = () => {
            clearTimeout(timer)
            if (isOver) {
                return
            }
            const wait = errors > 0 ? ASK_AFTER_ERRORS[Math.min(errors, ASK_AFTER_ERRORS.length) - 1] : ASK
            timer = setTimeout(ask, document.hidden ? ASK_HIDDEN : wait)
        }
        const question = async () => {
            const response = await fetch(head.dataset.news, {
                method: 'POST',
                redirect: 'manual',
                cache: 'no-store',
                headers: {
                    Accept: 'application/json',
                    'Content-Type': 'application/json',
                    'X-CSRF-TOKEN': document.querySelector('meta[name="csrf-token"]').content,
                },
                // The last message that was drawn comes with the conversation (T1728 (b)). Until then nothing counts as shown.
                body: JSON.stringify({ conversation: Number(page.dataset.conversation) || null, message: null }),
                signal: AbortSignal.timeout(20_000),
            })
            if (endsWith(response)) {
                end()

                return null
            }

            return response.ok ? await response.json() : null
        }
        const ask = async () => {
            if (isOver) {
                return
            }
            if (isAsking) {
                askAgain = true

                return
            }
            clearTimeout(timer)
            isAsking = true
            const answer = await question().catch(() => null)
            isAsking = false
            if (isOver) {
                return
            }
            errors = answer === null ? errors + 1 : 0
            stale.hidden = answer !== null
            if (answer !== null) {
                show(answer.new)
                newestMark = answer.list
                draw()
            }
            if (askAgain) {
                askAgain = false
                ask()
            } else {
                plan()
            }
        }

        // Livewire would open a window of its own over what somebody is writing.
        window.Livewire.interceptRequest(({ onError, onFailure }) => {
            onError(({ response, preventDefault }) => {
                preventDefault()
                if (endsWith(response)) {
                    end()
                } else {
                    stale.hidden = isOver
                }
            })
            onFailure(() => {
                stale.hidden = isOver
            })
        })
        window.Livewire.hook('morphed', tick)
        document.addEventListener('visibilitychange', () => (document.hidden ? plan() : ask()))

        // M2: the arrows go from one conversation to the next. Enter opens it, because it is a link.
        page.addEventListener('keydown', (event) => {
            const row = event.target.closest('[data-row]')
            const step = { ArrowDown: 1, ArrowUp: -1 }[event.key]
            if (!row || !step || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) {
                return
            }
            const rows = [...page.querySelectorAll('[data-row]')]
            event.preventDefault()
            rows[rows.indexOf(row) + step]?.focus()
        })

        show(Number(count.dataset.new))
        tick()
        setInterval(tick, TICK)
        plan()
    }

    document.addEventListener('livewire:initialized', start, { once: true })
})()
