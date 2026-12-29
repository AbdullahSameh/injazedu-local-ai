{{--
    Organisation › Channels (PF-M4b, specs/022 contracts/channels-panel.md P1, R, D-PF-151): four sections. `$overview` is an
    `App\Support\ChannelsOverview`, and `$button(name, arguments)` gives a row's button.
--}}
@php
    $locked = __('Comes with the next release');
    $connections = $overview->connections();
@endphp
<x-filament-panels::page>
    @include('filament.pages.channels.refresh')
    @include('filament.pages.channels.verify-token')

    @if ($this->revokeInMeta)
        <x-filament::callout color="warning" icon="heroicon-o-exclamation-triangle" :heading="__('Revoke the former token in Meta too. We cannot do that.')" />
    @endif

    <x-filament::section :heading="__('Numbers')">
        <x-slot name="afterHeader">{{ $button('add_number', [], false) }}</x-slot>
        @forelse ($overview->numbers() as $number)
            <x-channels.row :name="$number->display_name" :key="'number-'.$number->id">
                <x-slot name="badges">
                    <x-filament::badge :color="['active' => 'success', 'paused' => 'warning', 'restricted' => 'danger'][$number->status] ?? 'gray'">{{ $number->stateLabel() }}</x-filament::badge>
                    <x-filament::badge color="gray" icon="heroicon-m-lock-closed" :title="$locked">{{ __('Sending messages') }}: {{ $locked }}</x-filament::badge>
                </x-slot>
                <span>{{ __('Phone number ID') }} <bdi dir="ltr">{{ $number->external_id }}</bdi></span>
                <span>{{ __('WhatsApp account') }}: <bdi>{{ $overview->accounts()[$number->whatsapp_account_id]->name }}</bdi></span>
                <span>{{ __(':done of :all steps', ['done' => count(array_filter($number->steps)), 'all' => count($number->steps)]) }}</span>
                <x-slot name="actions">
                    {{ $button('number_steps', ['number' => $number->id]) }}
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
            <x-channels.row :name="$account->name" :key="'account-'.$account->id">
                <x-slot name="badges">
                    @if ($account->isSuspended())
                        <x-filament::badge color="danger">{{ __('Account suspended') }}</x-filament::badge>
                    @else
                        <x-filament::badge :color="$account->isConfirmed() ? 'success' : 'warning'">{{ $account->isConfirmed() ? __('Confirmed') : __('Not confirmed yet') }}</x-filament::badge>
                    @endif
                </x-slot>
                <span>{{ __('WABA ID') }} <bdi dir="ltr">{{ $account->waba_id }}</bdi></span>
                <x-slot name="actions">
                    {{ $button('edit_whatsapp_account', ['account' => $account->id]) }}
                    {{ $button('connect_through_app', ['account' => $account->id]) }}
                    @if ($superAdmin && ! $account->isConfirmed())
                        {{ $button('confirm_account', ['account' => $account->id, 'waba_id' => $account->waba_id]) }}
                    @elseif ($superAdmin)
                        {{ $button($account->isSuspended() ? 'resume_account' : 'suspend_account', ['account' => $account->id]) }}
                    @endif
                </x-slot>
                <x-slot name="below">
                    @foreach ($connections->where('whatsapp_account_id', $account->id) as $connection)
                        <x-channels.row :name="$overview->app($connection->app_id)->name" :key="'connection-'.$connection->id" nested>
                            <x-slot name="badges">
                                @if ($connection->for_sending)
                                    <x-filament::badge color="info">{{ __('Sends through this app') }}</x-filament::badge>
                                @else
                                    <x-filament::badge color="gray">{{ __('Receives only') }}</x-filament::badge>
                                @endif
                            </x-slot>
                            <span>{{ __('Access token') }}: <bdi dir="auto">{{ $overview->tokenName($connection->token_id) }}</bdi></span>
                            <x-slot name="actions">
                                {{ $button('choose_token', ['connection' => $connection->id]) }}
                                @unless ($connection->for_sending)
                                    {{ $button('send_through_app', ['connection' => $connection->id]) }}
                                @endunless
                                {{ $button('end_connection', ['connection' => $connection->id]) }}
                            </x-slot>
                        </x-channels.row>
                    @endforeach
                </x-slot>
            </x-channels.row>
        @empty
            <p>{{ __('No WhatsApp account yet') }}</p>
        @endforelse
    </x-filament::section>

    <x-filament::section :heading="__('Access tokens')" :description="__('Use a token of a System User. If it has an end date in Meta, enter it here.')">
        <x-slot name="afterHeader">{{ $button('add_access_token', [], false) }}</x-slot>
        @forelse ($overview->tokens() as ['token' => $token, 'secret' => $secret])
            <x-channels.row :name="$secret?->fingerprint ?? __('Not set')" :key="'token-'.$token->id">
                <x-slot name="badges">
                    @if ($secret)
                        @include('filament.pages.channels.secret-state', ['secret' => $secret, 'lookedAt' => true])
                        @if ($ending = \App\Support\ChannelStatus::ending($secret->expires_on))
                            <x-filament::badge :color="$ending === 'over' ? 'danger' : 'warning'">{{ \App\Support\ChannelStatus::endDate($secret->expires_on) }}</x-filament::badge>
                        @endif
                    @endif
                </x-slot>
                <span>{{ __('Meta app') }}: <bdi>{{ $overview->app($token->app_id)->name }}</bdi></span>
                @if ($secret)
                    <span>{{ $overview->setBy($secret) }}</span>
                    @unless ($ending)
                        <span>{{ \App\Support\ChannelStatus::endDate($secret->expires_on) }}</span>
                    @endunless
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
