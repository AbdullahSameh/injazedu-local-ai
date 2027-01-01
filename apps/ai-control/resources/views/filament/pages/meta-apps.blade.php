{{-- Platform › Meta apps (PF-M4b, specs/022 contracts/channels-panel.md P2). --}}
<x-filament-panels::page>
    @include('filament.pages.channels.refresh')
    @include('filament.pages.channels.verify-token')

    {{ $this->table }}
</x-filament-panels::page>
