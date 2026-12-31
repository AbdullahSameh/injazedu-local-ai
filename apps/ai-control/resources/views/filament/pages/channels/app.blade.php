{{--
    One Meta app (P3, R2, R3, R7, S7). `$card` is one of `ChannelsOverview::apps()`. Of an app that is not managed on this page
    it holds the name, the App ID and whether it works.
--}}
@php
    ['app' => $app, 'managed' => $managed, 'state' => $state, 'secret' => $secret, 'former' => $former] = $card;
    $status = \App\Support\ChannelStatus::class;
@endphp
<x-channels.row :name="$app->name" :key="'app-'.$app->id">
    <x-slot name="badges">
        <x-filament::badge :color="['works' => 'success', 'off' => 'gray'][$state] ?? 'danger'">{{ __($status::APP_STATES[$state]) }}</x-filament::badge>
    </x-slot>
    <span>{{ __('App ID') }} <bdi dir="ltr">{{ $app->meta_app_id }}</bdi></span>
    @unless ($managed)
        <span>{{ __('Managed by the platform') }}</span>
    @endunless
    @if ($managed)
        <x-slot name="actions">
            {{ $button('rename_meta_app', ['app' => $app->id]) }}
            {{ $button('switch_meta_app', ['app' => $app->id, 'on' => ! $app->enabled]) }}
        </x-slot>
        <x-slot name="below">
            {{-- 023 R6. The worker counts it every 30 seconds. --}}
            @if ($load = $card['load']?->lines())
                <p style="font-size: 0.875rem;">{{ $load['text'] }}</p>
                @if ($load['over'])
                    <p role="status" style="font-size: 0.875rem; font-weight: 600;">{{ $load['over'] }}</p>
                @endif
            @endif
            <x-channels.row :name="__('App secret')" :key="'app-secret-'.$app->id" nested>
                <x-slot name="badges">
                    @if ($secret)
                        @include('filament.pages.channels.secret-state', ['secret' => $secret, 'lookedAt' => $card['looked_at']])
                    @else
                        <x-filament::badge color="danger">{{ __('Not set') }}</x-filament::badge>
                    @endif
                </x-slot>
                @if ($secret)
                    <span>{{ __('Fingerprint') }} <bdi dir="ltr">{{ $secret->fingerprint }}</bdi></span>
                    <span>{{ $overview->setBy($secret) }}</span>
                @endif
                @if ($former)
                    <span>{{ __('The former secret :fingerprint is still accepted for receiving until :time.', ['fingerprint' => $former->fingerprint, 'time' => $status::time($former->valid_until)]) }}</span>
                @endif
                <x-slot name="actions">
                    {{ $button('set_app_secret', ['app' => $app->id, 'replace' => $secret !== null]) }}
                    @if ($former)
                        {{ $button('end_former_secret', ['app' => $app->id]) }}
                    @endif
                    @if ($secret)
                        {{ $button('revoke_app_secret', ['app' => $app->id]) }}
                    @endif
                </x-slot>
            </x-channels.row>

            @foreach ($card['addresses'] as ['address' => $address, 'token' => $token, 'looked_at' => $lookedAt])
                <x-channels.row :name="$address->tenant_id === null ? __('Main address') : __('Dedicated address')" :key="'address-'.$address->id" nested>
                    <x-slot name="badges">
                        <x-filament::badge :color="$address->enabled ? 'success' : 'gray'">{{ $address->enabled ? __('On') : __('Off') }}</x-filament::badge>
                    </x-slot>
                    <span x-data="{ copied: false }" style="display: inline-flex; flex-wrap: wrap; align-items: center; gap: 0.5rem;">
                        <code dir="ltr" style="overflow-wrap: anywhere;">{{ $address->url() }}</code>
                        <x-filament::link tag="button" size="sm" x-on:click="navigator.clipboard.writeText({{ \Illuminate\Support\Js::from($address->url()) }}).then(() => { copied = true })">
                            <span x-text="copied ? @js(__('Copied')) : @js(__('Copy'))">{{ __('Copy') }}</span>
                        </x-filament::link>
                    </span>
                    <x-slot name="actions">
                        {{ $button('switch_webhook_address', ['address' => $address->id, 'on' => ! $address->enabled]) }}
                        @if ($superAdmin)
                            {{ $button('look_for_owner_again', ['address' => $address->id]) }}
                        @endif
                    </x-slot>
                    <x-slot name="below">
                        <ul style="font-size: 0.875rem; display: grid; gap: 0.25rem;">
                            <li>{{ __('In Meta: open the app, then WhatsApp › Configuration. Enter this address and the verify token, and press "Verify and save".') }}</li>
                            @if ($address->tenant_id === null)
                                <li>{{ __('Only the main address receives news about templates and accounts.') }}</li>
                            @endif
                            @foreach ($status::addressLines($address->status, $superAdmin) as $line)
                                <li>{{ $line }}</li>
                            @endforeach
                            @if ($superAdmin && $address->recheck_requested_at)
                                <li>{{ __('The search was asked for :ago', ['ago' => $address->recheck_requested_at->diffForHumans()]) }}</li>
                            @endif
                        </ul>
                        @include('filament.pages.channels.receiving')
                        <x-channels.row :name="__('Verify token')" :key="'verify-token-'.$address->id" nested>
                            <x-slot name="badges">
                                @if ($token)
                                    @include('filament.pages.channels.secret-state', ['secret' => $token, 'lookedAt' => $lookedAt])
                                @else
                                    <x-filament::badge color="danger">{{ __('Not set') }}</x-filament::badge>
                                @endif
                            </x-slot>
                            @if ($token)
                                <span>{{ __('Fingerprint') }} <bdi dir="ltr">{{ $token->fingerprint }}</bdi></span>
                                <span>{{ $overview->setBy($token) }}</span>
                            @endif
                            <x-slot name="actions">
                                {{ $button('make_verify_token', ['address' => $address->id]) }}
                                @if ($token)
                                    {{ $button('revoke_verify_token', ['address' => $address->id]) }}
                                @endif
                            </x-slot>
                        </x-channels.row>
                    </x-slot>
                </x-channels.row>
            @endforeach
        </x-slot>
    @endif
</x-channels.row>
