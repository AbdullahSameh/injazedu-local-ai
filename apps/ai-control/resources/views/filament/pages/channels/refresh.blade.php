{{-- P6: look again every 30 seconds, but never while a form is open. A page that is not being looked at waits. --}}
<div
    wire:ignore
    x-data="{
        timer: null,
        init() { this.timer = setInterval(() => { if (! document.hidden && ! ($wire.mountedActions ?? []).length) { $wire.$refresh() } }, 30000) },
        destroy() { clearInterval(this.timer) },
    }"
    style="display: none;"
></div>
