{{-- Platform › Meta apps (PF-M4b, specs/022 contracts/channels-panel.md P2). --}}
<x-filament-panels::page>
    @include('filament.pages.channels.refresh')
    @include('filament.pages.channels.verify-token')

    @if ($waiting->isNotEmpty())
        <x-filament::section :heading="__('Waiting for confirmation')">
            @foreach ($waiting as $account)
                <x-channels.row :name="$account->tenant->name.' · '.$account->name" :key="'waiting-'.$account->id">
                    <span>{{ __('WABA ID') }} <bdi dir="ltr">{{ $account->waba_id }}</bdi></span>
                    <x-slot name="actions">{{ $button('confirm_account', ['account' => $account->id, 'waba_id' => $account->waba_id]) }}</x-slot>
                </x-channels.row>
            @endforeach
            @if ($waitingCount > $waiting->count())
                <p>{{ __('The oldest :shown of :count are shown. The others are on the pages of their organisations.', ['shown' => $waiting->count(), 'count' => $waitingCount]) }}</p>
            @endif
        </x-filament::section>
    @endif

    {{ $this->table }}
</x-filament-panels::page>
