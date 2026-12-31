{{--
    Organisation › Channels (PF-M4b, specs/022 contracts/channels-panel.md P1, R, D-PF-151; CM-M2, 023 P1): four sections. `$overview` is an
    `App\Support\ChannelsOverview`, and `$button(name, arguments)` gives a row's button.
--}}
@php($connections = $overview->connections())
<x-filament-panels::page>
    @include('filament.pages.channels.refresh', ['soon' => $overview->isAsking()])
    @include('filament.pages.channels.verify-token')

    @if ($warnings)
        <x-filament::callout color="danger" icon="heroicon-o-exclamation-triangle" :heading="__('Needs attention')" data-channel-warnings>
            <x-slot name="description">
                <ul style="display: grid; gap: 0.25rem;">
                    @foreach ($warnings as $warning)
                        <li>{{ $warning }}</li>
                    @endforeach
                </ul>
            </x-slot>
        </x-filament::callout>
    @endif

    @if ($this->revokeInMeta)
        <x-filament::callout color="warning" icon="heroicon-o-exclamation-triangle" :heading="__('Revoke the former token in Meta too. We cannot do that.')" />
    @endif

    <x-filament::section :heading="__('Numbers')">
        <x-slot name="afterHeader">{{ $button('add_number', [], false) }}</x-slot>
        @forelse ($overview->numbers() as $number)
            <x-channels.row :name="$number->display_name" :url="\App\Filament\Pages\ChannelNumberDetails::getUrl(['number' => $number->id])" :key="'number-'.$number->id">
                <x-slot name="badges">
                    @include('filament.pages.channels.number-state')
                    @foreach (['Receiving messages' => $number->ready->receiving, 'Sending messages' => $number->sending_enabled] as $what => $on)
                        <x-filament::badge :color="$on ? 'success' : 'gray'">{{ __($what) }}: {{ $on ? __('On') : __('Off') }}</x-filament::badge>
                    @endforeach
                </x-slot>
                @if ($meta = $overview->metaNumber($number))
                    <span><bdi dir="ltr">{{ $meta->display_phone }}</bdi></span>
                    @include('filament.pages.channels.in-meta')
                @else
                    <span>{{ __('Phone number ID') }} <bdi dir="ltr">{{ $number->external_id }}</bdi></span>
                @endif
                <span>{{ __('WhatsApp account') }}: <bdi>{{ $overview->accounts()[$number->whatsapp_account_id]->name }}</bdi></span>
                <span>{{ __(':done of :all steps', ['done' => count(array_filter($number->steps)), 'all' => count($number->steps)]) }}</span>
                <x-slot name="actions">
                    {{ $button('edit_number', ['number' => $number->id]) }}
                    @if ($number->status === 'active')
                        {{ $button('pause_number', ['number' => $number->id]) }}
                    @elseif ($number->status === 'paused')
                        {{ $button('resume_number', ['number' => $number->id]) }}
                    @endif
                    @if ($number->status === 'disconnected')
                        {{ $button('reconnect_number', ['number' => $number->id]) }}
                    @else
                        {{ $button('disconnect_number', ['number' => $number->id]) }}
                    @endif
                </x-slot>
            </x-channels.row>
        @empty
            <p>{{ __('No number yet') }}</p>
        @endforelse
    </x-filament::section>

    <x-filament::section :heading="__('WhatsApp accounts')" :description="__('Meta calls it a Messaging account. Its ID is the WABA ID.')">
        <x-slot name="afterHeader">{{ $button('add_whatsapp_account', [], false) }}</x-slot>
        @forelse ($overview->accounts() as $account)
            <x-channels.row :name="$account->name" :url="\App\Filament\Pages\WhatsappAccountDetails::getUrl(['account' => $account->id])" :key="'account-'.$account->id">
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
                    @foreach ($connections->where('whatsapp_account_id', $account->id) as $connection)
                        @include('filament.pages.channels.connection')
                    @endforeach
                </x-slot>
            </x-channels.row>
        @empty
            <p>{{ __('No WhatsApp account yet') }}</p>
        @endforelse
    </x-filament::section>

    <x-filament::section :heading="__('Access tokens')" :description="__('Use a token of a System User. We ask Meta when it ends, and renew it before that.')">
        <x-slot name="afterHeader">{{ $button('add_access_token', [], false) }}</x-slot>
        @forelse ($overview->tokens() as ['token' => $token, 'secret' => $secret])
            <x-channels.row :name="$secret?->fingerprint ?? __('Not set')" :key="'token-'.$token->id">
                <x-slot name="badges">
                    @if ($secret)
                        @include('filament.pages.channels.secret-state', ['secret' => $secret, 'lookedAt' => true])
                        @php($end = \App\Support\ChannelStatus::tokenEnd($token, $secret))
                        @if ($end['color'] !== 'gray')
                            <x-filament::badge :color="$end['color']">{{ $end['text'] }}</x-filament::badge>
                        @endif
                    @endif
                </x-slot>
                <span>{{ __('Meta app') }}: <bdi>{{ $overview->app($token->app_id)->name }}</bdi></span>
                @if ($secret)
                    <span>{{ $overview->setBy($secret) }}</span>
                    @if ($end['color'] === 'gray')
                        <span>{{ $end['text'] }}</span>
                    @endif
                @endif
                <x-slot name="actions">
                    {{ $button('set_access_token', ['token' => $token->id, 'replace' => $secret !== null]) }}
                    @if ($secret)
                        {{ $button('revoke_access_token', ['token' => $token->id]) }}
                    @endif
                </x-slot>
            </x-channels.row>
        @empty
            <p>{{ __('No access token yet') }}</p>
        @endforelse
    </x-filament::section>

    <x-filament::section :heading="__('Meta apps and webhook addresses')">
        <x-slot name="afterHeader">{{ $button('add_own_app', [], false) }}</x-slot>
        @forelse ($overview->apps() as $card)
            @include('filament.pages.channels.app', ['card' => $card, 'overview' => $overview, 'button' => $button, 'superAdmin' => $superAdmin])
        @empty
            <p>{{ __('Start with a Meta app: add your own, or ask the platform for a shared one.') }}</p>
        @endforelse
    </x-filament::section>
</x-filament-panels::page>
