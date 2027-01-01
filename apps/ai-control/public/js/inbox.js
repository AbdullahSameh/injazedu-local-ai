/*
 * The inbox in the browser (CM-M3; specs/024-cm-m3-unified-inbox/contracts/news-and-load.md J, inbox-page.md M2).
 *
 * It asks "anything new?" and has the list or the conversation drawn again when its mark changed. It holds no rule: what somebody may see or do, who has a
 * conversation and since when a customer waits all come from the server. Served as it is, without a build step (D-CM-101).
 */
(() => {
    const ASK = 4_000
    const ASK_HIDDEN = 30_000
    const ASK_AFTER_ERRORS = [4_000, 8_000, 16_000, 30_000]
    const DRAW_AT_MOST = 10_000
    const DRAW_AT_LEAST = 60_000
    const TICK = 15_000
    /** E2: from so many characters on, they are counted. */
    const COUNTED_FROM = 3_900
    /** So near to the end counts as being there. */
    const AT_THE_END = 40
    /** As in the stylesheet: two parts beside each other, and three. */
    const [TWO, THREE] = ['(min-width: 64rem)', '(min-width: 87.5rem)'].map((width) => window.matchMedia(width))
    /** Signed out, the session has ended, or the permission or the organisation is gone. */
    const OVER = [401, 403, 404, 419]

    const start = () => {
        const page = document.querySelector('[data-inbox]')
        if (!page) {
            return
        }
        const head = page.querySelector('[data-news]')
        const [count, stale, ended] = ['[data-new]', '[data-stale]', '[data-ended]'].map((part) => page.querySelector(part))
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
            showDraft()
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

        // The open conversation: a part of its own, and another one for each conversation (D-CM-94).
        let talk = null
        const open = () => page.querySelector('[data-part]')
        const within = (part) => talk.part.querySelector(part)
        const items = () => [...talk.part.querySelectorAll('[data-item]')]
        const wordsOf = (item, parts) => [...item.querySelectorAll(parts)].map((part) => part.textContent.trim()).join(' ')
        const isAtTheEnd = (box) => box.scrollHeight - box.scrollTop - box.clientHeight < AT_THE_END

        const goDown = () => {
            const box = within('[data-talk]')
            if (box) {
                box.scrollTop = box.scrollHeight
            }
            unread(0)
        }
        // J4: how many came while somebody reads further up.
        const unread = (number) => {
            const line = within('[data-below]')
            talk.unread = number
            if (line) {
                line.hidden = number === 0
                line.textContent = line.dataset.words.replace(':count', number)
            }
        }

        const begin = () => {
            const part = open()
            if (part === (talk?.part ?? null)) {
                return
            }
            const former = talk
            talk = part && { part, id: Number(part.dataset.part), drawnMark: part.dataset.mark, newestMark: part.dataset.mark, isDrawing: false, unread: 0, place: null, isAtTheEnd: true }
            if (talk) {
                const box = within('[data-talk]')
                adoptTyped()
                showDraft()
                goDown()
                let height = box?.clientHeight
                box?.addEventListener('scroll', () => {
                    // Until its new height was answered below, where it stands says nothing about the person.
                    if (talk?.part === part && box.clientHeight === height) {
                        talk.isAtTheEnd = isAtTheEnd(box)
                        if (talk.unread > 0 && talk.isAtTheEnd) {
                            unread(0)
                        }
                    }
                }, { passive: true })
                // The field grows while somebody writes. Whoever stood at the end still does.
                box && new ResizeObserver(() => {
                    height = box.clientHeight
                    if (talk?.part === part && talk.isAtTheEnd) {
                        goDown()
                    }
                }).observe(box)
                if (former?.leadsTo === talk.id) {
                    within('[data-typed]')?.focus()
                } else if (!TWO.matches) {
                    within('[data-goes-back]')?.focus()
                }
                ask()
            } else if (former?.isLeft) {
                page.querySelector(`[data-row="${former.isLeft}"]`)?.focus()
            }
        }

        // J3: at once, because somebody is looking at it.
        const drawTalk = async () => {
            const mine = talk
            if (!mine || mine.isDrawing || document.hidden || !mine.newestMark || mine.newestMark === mine.drawnMark) {
                return
            }
            const mark = mine.newestMark
            mine.isDrawing = true
            try {
                await Promise.race([window.Livewire.find(mine.part.getAttribute('wire:id')).$refresh(), new Promise((_, refuse) => setTimeout(refuse, 20_000))])
                mine.drawnMark = mark
            } catch {
                // It is still due, and is tried again.
            }
            mine.isDrawing = false
        }

        // J4: where somebody is reading, before and after it was drawn again.
        const keepPlace = () => {
            const box = within('[data-talk]')
            const top = box?.getBoundingClientRect().top
            const all = box ? items() : []
            talk.place = box && {
                isAtTheEnd: isAtTheEnd(box),
                first: all[0]?.dataset.item,
                keys: new Set(all.map((item) => item.dataset.item)),
                last: Number(talk.part.dataset.last) || 0,
                seen: all.filter((item) => item.getBoundingClientRect().bottom > top).map((item) => [item.dataset.item, item.getBoundingClientRect().top]),
            }
        }
        const findPlace = () => {
            const [place, box] = [talk.place, within('[data-talk]')]
            talk.place = null
            if (!place || !box) {
                return
            }
            const all = items()
            const byKey = new Map(all.map((item) => [item.dataset.item, item]))
            const fresh = all.filter((item) => item.matches('.inbox-item-customer') && !place.keys.has(item.dataset.item) && Number(item.dataset.item.split('-')[1]) > place.last)
            if (fresh.length > 0) {
                // M3
                within('[data-says]').textContent = fresh.map((item) => wordsOf(item, '[data-writer], [data-word], [data-file], [data-text]')).join('\n')
            }
            const hasEarlier = place.first !== all[0]?.dataset.item && byKey.has(place.first)
            if (talk.isSending || (place.isAtTheEnd && !hasEarlier)) {
                goDown()

                return
            }
            const [key, top] = place.seen.find(([key]) => byKey.has(key)) ?? []
            if (key) {
                box.scrollTop += byKey.get(key).getBoundingClientRect().top - top
            }
            unread(talk.unread + fresh.length)
        }

        // E4, Together T4: what is typed in each conversation, with the number of its request. It is only here until the server has said yes.
        const drafts = new Map()
        const draftOf = (conversation) => {
            if (!drafts.has(conversation)) {
                drafts.set(conversation, { text: '', request: null, answers: null, says: null, isSending: false })
            }

            return drafts.get(conversation)
        }
        const adoptTyped = () => {
            const typed = within('[data-typed]')?.value
            if (typed && !drafts.has(talk.id)) {
                draftOf(talk.id).text = typed // Before this script was there.
            }
        }
        const showDraft = () => {
            if (!talk || !within('[data-field]')) {
                return
            }
            const draft = draftOf(talk.id)
            const [typed, count, answering, copies] = ['[data-typed]', '[data-count]', '[data-answering]', '[data-copies-typed]'].map(within)
            const [length, most] = [[...draft.text.trim()].length, Number(typed.dataset.most)]
            if (typed.value !== draft.text) {
                typed.value = draft.text
            }
            typed.readOnly = draft.isSending
            within('[data-sends]').disabled = length === 0 || draft.isSending || isOver
            count.textContent = length < COUNTED_FROM ? '' : `${length} / ${most}`
            count.classList.toggle('inbox-too-long', length > most)
            answering.hidden = draft.answers === null
            answering.firstElementChild.textContent = answering.firstElementChild.dataset.words.replace(':text', () => draft.answers?.text ?? '')
            within('[data-refused]').textContent = (!isOver && draft.says) || ''
            // J6
            copies.dataset.copy = draft.text
            copies.hidden = !isOver || length === 0
        }

        // J1: an act of the person, and then at once the question what is new. The list shows it without its usual rest.
        const act = async (mine, name, ...values) => {
            let answer = null
            try {
                answer = await Promise.race([window.Livewire.find(mine.part.getAttribute('wire:id')).$call(name, ...values), new Promise((_, refuse) => setTimeout(refuse, 20_000))])
            } catch {
                // Whether it was done is not known. The same request can be sent again.
            }
            drawnAt = 0
            ask()

            return answer
        }
        // Together T5: the customer has a newer conversation. The page goes there, and the text comes along.
        const goOn = (mine, answer) => {
            if (!answer?.goesTo) {
                return
            }
            const [from, to] = [draftOf(mine.id), draftOf(answer.goesTo)]
            to.text = [to.text, from.text].filter(Boolean).join('\n\n')
            to.says = answer.says
            Object.assign(from, { text: '', request: null, answers: null })
            if (talk === mine) {
                mine.leadsTo = answer.goesTo
                wire.$set('conversation', String(answer.goesTo))
            }
        }
        const send = async () => {
            const mine = talk
            const draft = draftOf(mine.id)
            const text = draft.text.trim()
            if (text === '' || draft.isSending || isOver) {
                return
            }
            const noAnswer = within('[data-field]').dataset.noAnswer
            const wasInside = within('[data-field]').contains(document.activeElement)
            draft.request ??= crypto.randomUUID()
            draft.isSending = mine.isSending = true
            showDraft()
            const answer = await act(mine, 'send', text, draft.request, draft.answers?.id ?? null)
            draft.isSending = mine.isSending = false
            if (answer?.why === null) {
                Object.assign(draft, { text: '', request: null, answers: null, says: null })
            } else {
                draft.says = answer?.says ?? (isOver ? null : noAnswer)
                draft.request = answer?.why === 'sent_before' ? null : draft.request
            }
            goOn(mine, answer)
            showDraft()
            if (talk === mine && wasInside) {
                within('[data-typed]')?.focus()
            }
        }
        // Together Z1: with the last message that stands on the page.
        const setState = async (state) => {
            const mine = talk
            const answer = await act(mine, 'setState', state, Number(mine.part.dataset.last) || null)
            draftOf(mine.id).says = answer?.says ?? null
            goOn(mine, answer)
            showDraft()
        }
        const answerIt = (item) => {
            draftOf(talk.id).answers = item && { id: Number(item.dataset.item.split('-')[1]), text: wordsOf(item, '[data-word], [data-file], [data-text]') }
            showDraft()
            within('[data-typed]').focus()
        }
        page.addEventListener('input', (event) => {
            if (event.target.matches('[data-typed]')) {
                Object.assign(draftOf(talk.id), { text: event.target.value, says: null })
                showDraft()
            }
        })
        page.addEventListener('submit', (event) => {
            if (event.target.matches('[data-field]')) {
                event.preventDefault()
                send()
            }
        })
        page.addEventListener('keydown', (event) => {
            if (event.key === 'Enter' && (event.ctrlKey || event.metaKey) && !event.isComposing && event.target.matches('[data-typed]')) {
                event.preventDefault()
                send()
            }
        })

        // M1, M2: the customer over the conversation. On a phone nothing behind it can be reached.
        const about = (isOpen, isByHand = true) => {
            const sides = talk && within('[data-sides]')
            if (!sides) {
                return
            }
            sides.classList.toggle('inbox-about-is-open', isOpen)
            within('[data-opens-about]').setAttribute('aria-expanded', String(isOpen))
            within('[data-main]').inert = isOpen && !TWO.matches
            if (isByHand) {
                within(isOpen ? '[data-closes-about]' : '[data-opens-about]').focus()
            }
        }
        const isAboutOpen = () => Boolean(talk && within('.inbox-about-is-open'))
        TWO.addEventListener('change', () => about(isAboutOpen(), false))

        const copy = async (button) => {
            try {
                await navigator.clipboard.writeText(button.dataset.copy)
            } catch {
                return
            }
            button.textContent = button.dataset.copied
            within('[data-says]').textContent = button.dataset.copied
            setTimeout(() => {
                button.textContent = button.dataset.word
            }, 2_000)
        }
        const goTo = (key) => {
            const item = within(`[data-item="${key}"]`)
            item?.scrollIntoView({ block: 'center' })
            item?.focus({ preventScroll: true })
        }
        page.addEventListener('click', (event) => {
            const pressed = event.target.closest('button')?.dataset ?? {}
            if ('goesBack' in pressed) {
                talk.isLeft = page.dataset.conversation
            } else if ('opensAbout' in pressed) {
                about(!isAboutOpen())
            } else if ('closesAbout' in pressed) {
                about(false)
            } else if ('below' in pressed) {
                goDown()
                within('[data-talk]').focus()
            } else if ('goesTo' in pressed) {
                goTo(pressed.goesTo)
            } else if ('sets' in pressed) {
                setState(pressed.sets)
            } else if ('answersIt' in pressed) {
                answerIt(event.target.closest('[data-item]'))
            } else if ('answersNothing' in pressed) {
                answerIt(null)
            } else if ('copy' in pressed) {
                copy(event.target.closest('button'))
            }
        })
        page.addEventListener('keydown', (event) => {
            if (event.key === 'Escape' && !THREE.matches && isAboutOpen()) {
                event.preventDefault()
                about(false)
            }
        })

        // J1, J2, J5
        const plan = () => {
            clearTimeout(timer)
            if (isOver) {
                return
            }
            const wait = errors > 0 ? ASK_AFTER_ERRORS[Math.min(errors, ASK_AFTER_ERRORS.length) - 1] : ASK
            timer = setTimeout(ask, document.hidden ? ASK_HIDDEN : wait)
        }
        const question = async (conversation) => {
            const response = await fetch(head.dataset.news, {
                method: 'POST',
                redirect: 'manual',
                cache: 'no-store',
                headers: {
                    Accept: 'application/json',
                    'Content-Type': 'application/json',
                    'X-CSRF-TOKEN': document.querySelector('meta[name="csrf-token"]').content,
                },
                // Together R1: what somebody sees counts as shown, and only then.
                body: JSON.stringify({ conversation, message: (!document.hidden && Number(talk?.part.dataset.last)) || null }),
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
            const conversation = Number(page.dataset.conversation) || null
            const answer = await question(conversation).catch(() => null)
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
                // Somebody may have gone to another conversation meanwhile.
                if (talk && conversation === Number(page.dataset.conversation)) {
                    talk.newestMark = answer.conversation
                    drawTalk()
                }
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
        const isTalk = (component) => talk !== null && component.el === talk.part
        window.Livewire.hook('morph', ({ component }) => isTalk(component) && keepPlace())
        window.Livewire.hook('morphed', ({ component }) => {
            if (isTalk(component)) {
                findPlace()
            }
            begin()
            tick()
        })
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
        begin()
    }

    document.addEventListener('livewire:initialized', start, { once: true })
})()
