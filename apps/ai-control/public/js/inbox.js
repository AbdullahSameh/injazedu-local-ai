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
    /** E2: so many characters before the most, they are counted: from 3,900 on, and beside a file from 828 on. */
    const COUNTED_BEFORE = 196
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
        const locale = head.dataset.locale
        const inUnits = (amount, unit) =>
            new Intl.NumberFormat(`${locale}-u-nu-latn`, { style: 'unit', unit, unitDisplay: locale === 'ar' ? 'long' : 'short' }).format(amount)
        const inWords = (seconds) => {
            const minutes = Math.max(1, Math.floor(seconds / 60))

            return minutes < 60 ? inUnits(minutes, 'minute') : minutes < 48 * 60 ? inUnits(Math.floor(minutes / 60), 'hour') : inUnits(Math.floor(minutes / 1440), 'day')
        }
        // E6: an end is told to the minute, and the last one is not "0 min".
        const inHoursAndMinutes = (seconds) => {
            const minutes = Math.ceil(seconds / 60)
            const parts = [[Math.floor(minutes / 60), 'hour'], [minutes % 60, 'minute']].filter(([amount]) => amount > 0)

            return new Intl.ListFormat(locale, { type: 'unit', style: 'narrow' }).format(parts.map(([amount, unit]) => inUnits(amount, unit)))
        }
        const tick = () => {
            for (const clock of page.querySelectorAll('[data-waits]')) {
                const words = clock.dataset.waits.replace(':time', inWords((Date.now() + ahead - Date.parse(clock.dateTime)) / 1_000))
                if (clock.textContent !== words) {
                    clock.textContent = words
                }
            }
            showDraft()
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
                talk.stands = stands()
                watchFiles()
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
                    focusField()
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
                drafts.set(conversation, { text: '', file: null, request: null, answers: null, template: null, says: null, isTaken: false, isSending: false })
            }

            return drafts.get(conversation)
        }
        const adoptTyped = () => {
            const typed = within('[data-typed]')?.value
            if (typed && !drafts.has(talk.id)) {
                draftOf(talk.id).text = typed // Before this script was there.
            }
        }
        // E5: something stands in place of the field, and nothing is written in it.
        const isClosed = () => within('[data-writing]').hasAttribute('data-closed')
        // E6: at the end of the 24 hours the page says so by itself. Until when they last, the server has said.
        const showTimeLeft = () => {
            const left = within('[data-left]')
            if (!left) {
                return
            }
            const seconds = (Date.parse(left.dataset.left) - Date.now() - ahead) / 1_000
            if (seconds > 0) {
                talk.isOverSaid = false
                left.textContent = left.dataset.words.replace(':time', inHoursAndMinutes(seconds))
            } else if (!left.hidden) {
                const over = within('[data-over]')
                left.hidden = true
                over.hidden = false
                within('[data-writing]').setAttribute('data-closed', '')
                if (!talk.isOverSaid) {
                    talk.isOverSaid = true
                    within('[data-says]').textContent = over.textContent
                }
            }
        }
        const showDraft = () => {
            if (!talk || !within('[data-writing]')) {
                return
            }
            const draft = draftOf(talk.id)
            const says = (!isOver && draft.says) || ''
            const whose = within('[data-whose]')
            within('[data-refused]').textContent = says
            if (whose) {
                whose.hidden = draft.isTaken && !isOver // The refusal names them already.
            }
            showTimeLeft()
            for (const line of talk.part.querySelectorAll('[data-why], [data-over]')) {
                line.classList.toggle('inbox-said', says !== '' && line.textContent === says) // So does this one.
            }
            talk.part.toggleAttribute('data-shut', isClosed() || draft.template !== null) // What would bring something into the field waits.
            showTemplate(draft)
            const [typed, count, answering, copies] = ['[data-typed]', '[data-count]', '[data-answering]', '[data-copies-typed]'].map(within)
            const [length, most] = [[...draft.text.trim()].length, Number(draft.file ? typed.dataset.mostBesideAFile : typed.dataset.most)]
            if (typed.value !== draft.text) {
                typed.value = draft.text
            }
            typed.readOnly = draft.isSending || isClosed()
            within('[data-sends]').disabled = (draft.file ? !draft.file.signed : length === 0) || draft.isSending || isOver || isClosed()
            showFile(within('[data-field]'), draft)
            count.textContent = length < most - COUNTED_BEFORE ? '' : `${length} / ${most}`
            count.classList.toggle('inbox-too-long', length > most)
            answering.hidden = draft.answers === null
            answering.firstElementChild.textContent = answering.firstElementChild.dataset.words.replace(':text', () => draft.answers?.text ?? '')
            // J6, E5
            copies.dataset.copy = draft.text
            copies.hidden = !(isOver || isClosed()) || length === 0
        }
        // Files U: the file of a text or of a template. A template says itself whether it has one, and of which kind.
        const kindOf = (letter) => ('offers' in letter ? (letter.offers.find(({ id }) => id === letter.id)?.file ?? null) : 'any')
        const showFile = (form, letter) => {
            const [line, name, says, attaches] = ['[data-attached]', '[data-attached-name]', '[data-attached-says]', '[data-attaches]'].map((part) => form.querySelector(part))
            const file = letter.file
            line.hidden = file === null
            name.textContent = file?.name ?? ''
            says.textContent = file?.says ?? (file && !file.signed ? within('[data-field]').dataset.uploading.replace(':percent', file.percent) : '')
            says.classList.toggle('inbox-too-long', Boolean(file?.says))
            attaches.hidden = kindOf(letter) === null
            attaches.disabled = line.lastElementChild.disabled = letter.isSending || isOver
        }
        const choose = (form) => {
            const [kind, chosen] = [kindOf(letterOf(form)), form.querySelector('[data-chosen]')]
            const files = JSON.parse(within('[data-field]').dataset.files)
            chosen.accept = Object.keys(files).filter((ending) => [files[ending][0], 'any'].includes(kind)).map((ending) => `.${ending}`).join()
            chosen.value = ''
            chosen.click()
        }
        // It goes to the server when it is chosen, and stays with its text, also while somebody looks at another conversation. What it is called there, only
        // the server can make, and the reply brings it back.
        const attach = async (form, chosen) => {
            const [mine, letter, words] = [talk, letterOf(form), within('[data-field]').dataset]
            const [shownAs, most] = JSON.parse(words.files)[chosen.name.split('.').at(-1).toLowerCase()] ?? []
            const file = { name: chosen.name, percent: 0, signed: null, says: null, upload: new XMLHttpRequest() }
            const isKind = most && [shownAs, 'any'].includes(kindOf(letter))
            detach(letter)
            letter.file = file
            file.says = !isKind ? words.wrongKind : chosen.size > most ? words.tooLarge : null
            say(mine.id, null)
            showDraft()
            if (file.says) {
                return
            }
            const address = await call(mine, 'uploadAddress')
            const { upload } = file
            upload.upload.onprogress = ({ loaded, total }) => {
                file.percent = Math.floor((loaded / total) * 100)
                showDraft()
            }
            upload.onloadend = () => {
                let answer = null
                try {
                    answer = JSON.parse(upload.responseText)
                } catch {
                    // Something before the panel has answered, or nothing.
                }
                file.signed = (upload.status === 200 && answer?.paths?.[0]) || null
                // Only 422 has a sentence for somebody who writes.
                file.says = file.signed ? null : ((upload.status === 422 && Object.values(answer?.errors ?? {})[0]?.[0]) || words.notArrived)
                if ([401, 419].includes(upload.status)) {
                    ask() // The address was too old, or the session is over.
                }
                showDraft()
            }
            if (!address) {
                file.says = words.notArrived
                showDraft()
            } else if (!file.isGone) {
                const body = new FormData()
                body.append('files[]', chosen)
                upload.open('POST', address)
                upload.setRequestHeader('Accept', 'application/json')
                upload.setRequestHeader('X-CSRF-TOKEN', document.querySelector('meta[name="csrf-token"]').content)
                upload.send(body)
            }
        }
        const detach = (letter) => {
            if (letter.file) {
                letter.file.isGone = true
                letter.file.upload.abort()
                letter.file = null
            }
        }
        const letterOf = (form) => (form.matches('[data-template]') ? draftOf(talk.id).template : draftOf(talk.id))
        // E7: a template in place of the field, with what was chosen and typed. Which ones there are, and where each value stands, comes from the server.
        const showTemplate = (draft) => {
            const [form, opens, mine] = [within('[data-template]'), within('[data-opens-template]'), draft.template]
            form.hidden = mine === null
            within('[data-writing]').toggleAttribute('data-with-template', mine !== null)
            if (mine === null) {
                talk.offers = talk.offer = undefined

                return
            }
            const [choice, none, values, finished] = ['[data-chooses-template]', '[data-no-template]', '[data-values]', '[data-finished]'].map((part) => form.querySelector(part))
            const offer = mine.offers.find(({ id }) => id === mine.id) ?? null
            if (talk.offers !== mine.offers) {
                talk.offers = mine.offers
                choice.replaceChildren(choice.options[0], ...mine.offers.map(({ id, title }) => new Option(title, id)))
            }
            if (talk.offer !== offer) {
                talk.offer = offer
                values.replaceChildren(...Object.entries(offer?.fields ?? {}).map(([name, label]) => {
                    const [row, words, input] = ['label', 'bdi', 'input'].map((tag) => document.createElement(tag))
                    words.textContent = label
                    Object.assign(input, { value: mine.typed[name] ?? '', maxLength: Number(values.dataset.most), autocomplete: 'off', dir: 'auto' })
                    input.dataset.value = name
                    row.append(words, input)

                    return row
                }))
            }
            choice.value = offer?.id ?? ''
            choice.closest('.fi-input-wrp').hidden = mine.offers.length === 0
            none.hidden = mine.offers.length > 0
            finished.hidden = offer === null
            finished.replaceChildren(...(offer?.pieces ?? []).map((piece) => {
                const typed = typeof piece === 'string' ? piece : mine.typed[piece.field]?.trim()
                if (typed) {
                    return typed
                }
                const missing = document.createElement('mark')
                missing.textContent = offer.fields[piece.field]

                return missing
            }))
            form.firstElementChild.disabled = !opens || mine.isSending || isOver
            showFile(form, mine)
            form.querySelector('[data-sends-template]').disabled = form.firstElementChild.disabled || offer === null || Object.keys(offer.fields).some((name) => !mine.typed[name]?.trim())
                || (offer.file !== null && !mine.file?.signed)
        }
        // What was said of it is over when something else stands there: somebody else has the conversation, or the customer wrote again.
        const stands = () => [...talk.part.querySelectorAll('[data-whose], [data-why], [data-over]:not([hidden])')].map((line) => line.textContent).join('\n')
        const noticeWhatStands = () => {
            if (stands() !== talk.stands) {
                talk.stands = stands()
                say(talk.id, null)
            }
        }
        const say = (conversation, says, why = null) => Object.assign(draftOf(conversation), { says, isTaken: why === 'already_assigned' })

        // J1: an act of the person, and then at once the question what is new. The list shows it without its usual rest.
        const act = async (mine, name, ...values) => {
            const answer = await call(mine, name, ...values)
            drawnAt = 0
            ask()

            return answer
        }
        const call = async (mine, name, ...values) => {
            try {
                return await Promise.race([window.Livewire.find(mine.part.getAttribute('wire:id')).$call(name, ...values), new Promise((_, refuse) => setTimeout(refuse, 20_000))])
            } catch {
                return null // Whether it was done is not known. The same request can be sent again.
            }
        }
        // Together T5: the customer has a newer conversation. The page goes there, and the text comes along.
        const goOn = (mine, answer) => {
            if (!answer?.goesTo) {
                return
            }
            const [from, to] = [draftOf(mine.id), draftOf(answer.goesTo)]
            to.text = [to.text, from.text].filter(Boolean).join('\n\n')
            to.template ??= from.template
            to.file ??= from.file
            say(answer.goesTo, answer.says)
            Object.assign(from, { text: '', file: null, request: null, answers: null, template: null })
            if (talk === mine) {
                mine.leadsTo = answer.goesTo
                wire.$set('conversation', String(answer.goesTo))
            }
        }
        const send = async (form) => {
            const mine = talk
            const draft = draftOf(mine.id)
            const isTemplate = form.matches('[data-template]')
            // What leaves, with its request: the text, or the template beside it.
            const letter = letterOf(form)
            if (form.querySelector('[type=submit]').matches(':disabled') || letter.isSending) {
                return
            }
            const noAnswer = within('[data-field]').dataset.noAnswer
            const wasInside = form.contains(document.activeElement)
            letter.request ??= crypto.randomUUID()
            letter.isSending = mine.isSending = true
            showDraft()
            const answer = await (isTemplate
                ? act(mine, 'sendTemplate', letter.id, { ...letter.typed }, letter.request, letter.file?.signed ?? null)
                : act(mine, 'send', draft.text.trim(), letter.request, draft.answers?.id ?? null, letter.file?.signed ?? null))
            letter.isSending = mine.isSending = false
            if (answer?.why === null) {
                say(mine.id, null)
                Object.assign(draft, isTemplate ? { template: null } : { text: '', file: null, request: null, answers: null })
            } else {
                say(mine.id, answer?.says ?? (isOver ? null : noAnswer), answer?.why)
                letter.request = answer?.why === 'sent_before' ? null : letter.request
            }
            goOn(mine, answer)
            showDraft()
            if (talk === mine && wasInside) {
                focusField()
            }
        }
        // Where one goes on writing: in the field, or where it would stand.
        const focusField = () => {
            const draft = draftOf(talk.id)
            const place = draft.template !== null ? '[data-chooses-template]' : isClosed() && draft.text.trim() === '' ? '[data-opens-template]' : '[data-typed]'
            within(place)?.focus()
            if (document.activeElement === document.body) {
                within('[data-talk]').focus({ preventScroll: true })
            }
        }
        const openTemplate = async () => {
            const mine = talk
            const draft = draftOf(mine.id)
            if (draft.template === null) {
                const offers = await call(mine, 'templates')
                if (offers === null) {
                    return // The page says already that it is not up to date.
                }
                draft.template = { offers, id: null, typed: {}, file: null, request: null, isSending: false }
            } else {
                detach(draft.template)
                draft.template = null
            }
            if (talk === mine) {
                showDraft()
                focusField()
            }
        }
        // E8: the text of a refused reply. What is typed already is not thrown away without asking.
        const writeAgain = (item) => {
            const draft = draftOf(talk.id)
            const text = item.querySelector('[data-text]').textContent.trim()
            const isTyped = ![text, ''].includes(draft.text.trim())
            if (draft.isSending || isClosed() || (isTyped && !window.confirm(within('[data-field]').dataset.replaces))) {
                return
            }
            Object.assign(draft, { text, request: null })
            say(talk.id, null)
            showDraft()
            focusField()
        }
        // Every other act in the conversation: its state, who has it, and a reply that waits.
        const change = async (name, ...values) => {
            const mine = talk
            const answer = await act(mine, name, ...values)
            say(mine.id, answer?.says ?? null, answer?.why)
            goOn(mine, answer)
            showDraft()
        }
        const answerIt = (item) => {
            draftOf(talk.id).answers = item && { id: Number(item.dataset.item.split('-')[1]), text: wordsOf(item, '[data-word], [data-file], [data-text]') }
            showDraft()
            within('[data-typed]').focus()
        }
        page.addEventListener('input', (event) => {
            const [draft, { value, dataset }] = [talk && draftOf(talk.id), event.target]
            if ('chosen' in dataset) {
                if (event.target.files.length > 0) {
                    attach(event.target.form, event.target.files[0])
                }

                return
            }
            if ('typed' in dataset) {
                draft.text = value
            } else if ('choosesTemplate' in dataset) {
                detach(draft.template)
                Object.assign(draft.template, { id: Number(value) || null, typed: {} })
            } else if ('value' in dataset) {
                draft.template.typed[dataset.value] = value
            } else {
                return
            }
            say(talk.id, null)
            showDraft()
        })
        page.addEventListener('submit', (event) => {
            if (event.target.matches('[data-field], [data-template]')) {
                event.preventDefault()
                send(event.target)
            }
        })
        // E2: Enter alone sends nothing, in the values of a template neither.
        page.addEventListener('keydown', (event) => {
            if (event.key !== 'Enter' || event.isComposing || !event.target.matches('[data-typed], [data-value]')) {
                return
            }
            if (event.ctrlKey || event.metaKey) {
                event.preventDefault()
                send(event.target.form)
            } else if (event.target.matches('[data-value]')) {
                event.preventDefault()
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

        // Files V3: what this browser cannot show is taken away, and its link stays. A player asks for its beginning when it comes into view (V4).
        const cannotShow = (media) => {
            media.closest('[data-shown]').hidden = true
        }
        const comesIntoView = new IntersectionObserver((seen) => {
            for (const { target, isIntersecting } of seen) {
                if (isIntersecting) {
                    target.preload = 'metadata'
                    comesIntoView.unobserve(target)
                }
            }
        })
        const watchFiles = () => {
            for (const media of talk.part.querySelectorAll('[data-shown] :is(img, audio, video)')) {
                if (media.error || (media.complete && media.naturalWidth === 0)) {
                    cannotShow(media) // Before this script was there.
                } else if (media.preload === 'none') {
                    comesIntoView.observe(media)
                }
            }
        }
        page.addEventListener('error', ({ target }) => target.closest?.('[data-shown]') && cannotShow(target), true)
        // M7: a marked picture is asked for only here, and is gone with the window. Each time with another address: the browser would take it out of its memory
        // the second time, and that opening would not be recorded (M4).
        const enlarge = (button) => {
            const [large, picture] = [within('[data-large]'), new Image()]
            picture.src = button.dataset.enlarges + (button.closest('.inbox-marked') ? `?${Date.now()}` : '')
            picture.alt = ''
            picture.addEventListener('error', () => large.close())
            large.append(picture)
            large.showModal()
        }
        const closeLarge = () => {
            const large = talk && within('[data-large]')
            const shown = large?.querySelector('img')?.getAttribute('src').split('?')[0]
            if (shown && !within(`[data-enlarges="${shown}"]`)) {
                large.close() // M2: it was marked meanwhile, or the conversation is somebody else's.
            }
        }
        page.addEventListener('close', ({ target }) => target.matches('[data-large]') && target.querySelector('img')?.remove(), true)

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
                // Together Z1: with the last message that stands on the page.
                change('setState', pressed.sets, Number(talk.part.dataset.last) || null)
            } else if ('takes' in pressed) {
                change('take')
            } else if ('gives' in pressed) {
                change('assign', Number(pressed.gives) || null)
            } else if ('cancels' in pressed) {
                change('cancel', Number(event.target.closest('[data-item]').dataset.item.split('-')[1]))
            } else if ('writesAgain' in pressed) {
                writeAgain(event.target.closest('[data-item]'))
            } else if ('opensTemplate' in pressed || 'closesTemplate' in pressed) {
                openTemplate()
            } else if ('answersIt' in pressed) {
                answerIt(event.target.closest('[data-item]'))
            } else if ('answersNothing' in pressed) {
                answerIt(null)
            } else if ('copy' in pressed) {
                copy(event.target.closest('button'))
            } else if ('enlarges' in pressed) {
                enlarge(event.target.closest('button'))
            } else if ('closesLarge' in pressed || event.target.matches('[data-large]')) {
                within('[data-large]').close()
            } else if ('marks' in pressed) {
                pressed.marks === '' ? change('clearMark', Number(pressed.fileNumber)) : change('mark', Number(pressed.fileNumber), pressed.marks)
            } else if ('attaches' in pressed) {
                choose(event.target.form)
            } else if ('detaches' in pressed) {
                const form = event.target.form
                detach(letterOf(form))
                showDraft()
                form.querySelector('[data-attaches]').focus()
            }
        })
        page.addEventListener('keydown', (event) => {
            if (event.key === 'Escape' && !THREE.matches && isAboutOpen() && !event.target.closest('dialog')) {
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
        window.Livewire.hook('morph', ({ component }) => {
            if (isTalk(component)) {
                keepPlace()
                talk.hadFocus = talk.part.contains(document.activeElement)
            }
        })
        window.Livewire.hook('morphed', ({ component }) => {
            if (isTalk(component)) {
                findPlace()
                watchFiles()
                closeLarge()
                noticeWhatStands()
                showDraft()
                // M2: a button that is not offered any more takes the focus with it.
                if (talk.hadFocus && document.activeElement === document.body) {
                    within('[data-talk]')?.focus({ preventScroll: true })
                }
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
