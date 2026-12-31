{{--
    022 P6, 023 P6: look again every 30 seconds, or every 3 while an answer of Meta is on its way, but never while a form is open.
    A page that is not being looked at waits. The mark stands outside, because Livewire changes nothing inside `wire:ignore`.
--}}
@if ($soon ?? false)
    <div data-answer-on-its-way wire:key="answer-on-its-way" style="display: none;"></div>
@endif
<div
    wire:ignore
    x-data="{
        timer: null, waited: 0,
        look() {
            this.waited += 3
            const every = document.querySelector('[data-answer-on-its-way]') ? 3 : 30
            if (this.waited < every || document.hidden || ($wire.mountedActions ?? []).length) { return }
            this.waited = 0
            $wire.$refresh()
        },
        init() { this.timer = setInterval(() => this.look(), 3000) },
        destroy() { clearInterval(this.timer) },
    }"
    style="display: none;"
></div>
