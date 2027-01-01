{{-- One WhatsApp account (CM-M2, specs/023 contracts/channels-panel.md P3). --}}
<x-filament-panels::page>
    @include('filament.pages.channels.refresh', ['soon' => $overview->isAsking()])

    <x-filament::section>
        <x-channels.row :name="$account->name" key="account">
            <x-slot name="badges">@include('filament.pages.channels.account-state')</x-slot>
            <span>{{ __('WABA ID') }} <bdi dir="ltr">{{ $account->waba_id }}</bdi></span>
            <x-slot name="actions">
                {{ $button('edit_whatsapp_account', ['account' => $account->id]) }}
                {{ $button('connect_through_app', ['account' => $account->id]) }}
                @if ($superAdmin && $account->isConfirmed())
                    {{ $button($account->isSuspended() ? 'resume_account' : 'suspend_account', ['account' => $account->id]) }}
                @endif
            </x-slot>
            <x-slot name="below">
                @foreach ($connections as $connection)
                    @include('filament.pages.channels.connection')
                @endforeach
            </x-slot>
        </x-channels.row>
    </x-filament::section>

    <x-filament::section :heading="__('Numbers in Meta')">
        @forelse ($listed as $meta)
            @php($here = $ours->get($meta->external_id))
            <x-channels.row :name="$meta->title()" :url="$here ? \App\Filament\Pages\ChannelNumberDetails::getUrl(['number' => $here->id]) : null" :key="'listed-'.$meta->id">
                @include('filament.pages.channels.in-meta')
                <x-slot name="actions">
                    @if ($here)
                        <bdi>{{ $here->display_name }}</bdi>
                    @elseif ($account->isConnected())
                        {{ $button('add_number', ['account' => $account->id, 'external_id' => $meta->external_id]) }}
                    @else
                        <span>{{ __('Connect the account first.') }}</span>
                    @endif
                </x-slot>
            </x-channels.row>
        @empty
            <p>{{ __('No number yet') }}</p>
        @endforelse
    </x-filament::section>

    {{-- R8. State and category are Meta's own words, as its pages show them too. --}}
    <x-filament::section :heading="__('Message templates')">
        @if ($sending?->token_id)
            <x-slot name="afterHeader">{{ $button('read_templates', ['connection' => $sending->id], false) }}</x-slot>
        @endif
        @if ($reading && $reading['waiting'])
            <p>{{ __('Asking Meta…') }}</p>
        @elseif ($reading && $reading['last'] && $reading['last']->code !== 'ok')
            <p>{{ \App\Support\MetaWords::found($reading['last']->code) }} · {{ $reading['last']->answered_at->diffForHumans() }}</p>
        @endif
        @forelse ($templates['shown'] as $template)
            <x-channels.row :name="$template->name" :key="'template-'.$template->id">
                <x-slot name="badges">
                    <x-filament::badge :color="$template->stateColor()"><bdi dir="ltr">{{ $template->status }}</bdi></x-filament::badge>
                    @if ($quality = \App\Support\ChannelStatus::QUALITY[$template->quality] ?? null)
                        <x-filament::badge :color="\App\Support\ChannelStatus::QUALITY_COLORS[$template->quality]">{{ __($quality) }}</x-filament::badge>
                    @endif
                </x-slot>
                <span><bdi dir="ltr">{{ $template->language }}</bdi></span>
                <span><bdi dir="ltr">{{ strtoupper($template->category) }}</bdi></span>
                <span>{{ __('Read from Meta :ago', ['ago' => $template->synced_at->diffForHumans()]) }}</span>
                @if (filled($template->text()))
                    <x-slot name="below">
                        {{-- The page refreshes, and what somebody has opened stays open. --}}
                        <details wire:ignore.self style="font-size: 0.875rem;">
                            <summary style="cursor: pointer;">{{ __('Text') }}</summary>
                            <p dir="auto" style="white-space: pre-line; overflow-wrap: anywhere;">{{ $template->text() }}</p>
                        </details>
                    </x-slot>
                @endif
            </x-channels.row>
        @empty
            <p>{{ __('No template yet. Templates are made in Meta.') }}</p>
        @endforelse
        @if ($templates['all'] > $templates['shown']->count())
            <div style="display: flex; align-items: center; gap: 1rem; padding-block-start: 0.75rem;">
                <span>{{ __(':shown of :all', ['shown' => $templates['shown']->count(), 'all' => $templates['all']]) }}</span>
                {{ $button('more_templates') }}
            </div>
        @endif
    </x-filament::section>
</x-filament-panels::page>
