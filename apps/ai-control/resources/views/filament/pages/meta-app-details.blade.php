{{-- One platform app (PF-M4b, specs/022 contracts/channels-panel.md P3). --}}
<x-filament-panels::page>
    @include('filament.pages.channels.refresh')
    @include('filament.pages.channels.verify-token')

    <x-filament::section>
        @include('filament.pages.channels.app', ['card' => $card, 'overview' => $overview, 'button' => $button, 'superAdmin' => true])
    </x-filament::section>

    <x-filament::section :heading="__('Used by')">
        <x-slot name="afterHeader">{{ $button('give_app', [], false) }}</x-slot>
        @forelse ($organisations as $organisation)
            <x-channels.row :name="$organisation['name']" :key="'organisation-'.$organisation['id']">
                <span>{{ __('WhatsApp accounts') }}: {{ $organisation['accounts'] }}</span>
                <span>{{ __('Numbers') }}: {{ $organisation['numbers'] }}</span>
                <x-slot name="actions">{{ $button('withdraw_app', ['organisation' => $organisation['id']]) }}</x-slot>
            </x-channels.row>
        @empty
            <p>{{ __('No organisation uses it yet') }}</p>
        @endforelse
    </x-filament::section>
</x-filament-panels::page>
