{{--
    S5: the verify token, once. It comes as an event of the browser in the answer that made it, lives in this box alone, and is
    gone when the box is closed or the page is left. It is in no state of the page. Livewire writes the events of its last answer
    into the page's own element, so closing takes them out there too.
--}}
<div
    wire:ignore
    x-data="{
        token: null, address: null, copied: null,
        copy(what, text) { navigator.clipboard.writeText(text).then(() => { this.copied = what }) },
        close() {
            this.token = this.address = null
            const page = this.$root.closest('[wire\\:effects]')
            const effects = JSON.parse(page.getAttribute('wire:effects'))
            delete effects.dispatches
            page.setAttribute('wire:effects', JSON.stringify(effects))
        },
    }"
    x-on:verify-token-made.window="token = $event.detail.token; address = $event.detail.address; copied = null"
    x-show="token !== null"
    x-cloak
>
    <x-filament::section :heading="__('Verify token')" icon="heroicon-o-key" icon-color="warning">
        <p style="font-weight: 600;">{{ __('Copy the verify token now. It is not shown again.') }}</p>
        <p style="margin-top: 0.5rem;">{{ __('In Meta: open the app, then WhatsApp › Configuration. Enter this address and the verify token, and press "Verify and save".') }}</p>
        @foreach (['address' => __('Address'), 'token' => __('Verify token')] as $what => $label)
            <div style="display: flex; flex-wrap: wrap; align-items: center; gap: 0.5rem; margin-top: 0.75rem;">
                <span>{{ $label }}</span>
                <code dir="ltr" style="overflow-wrap: anywhere;" x-text="{{ $what }}"></code>
                <x-filament::button size="xs" color="gray" x-on:click="copy('{{ $what }}', {{ $what }})">
                    <span x-text="copied === '{{ $what }}' ? @js(__('Copied')) : @js(__('Copy'))"></span>
                </x-filament::button>
            </div>
        @endforeach
        <div style="margin-top: 1rem;">
            <x-filament::button size="sm" x-on:click="close()">{{ __('Close') }}</x-filament::button>
        </div>
    </x-filament::section>
</div>
