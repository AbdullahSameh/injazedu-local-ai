{{-- One WhatsApp number (CM-M2, specs/023 contracts/channels-panel.md P2, R1–R3, R9). --}}
<x-filament-panels::page>
    @include('filament.pages.channels.refresh', ['soon' => $overview->isAsking() || $testMessage?->isOnItsWay])

    <x-filament::section>
        <x-channels.row :name="$meta?->display_phone ?? $number->external_id" key="number">
            <x-slot name="badges">@include('filament.pages.channels.number-state')</x-slot>
            <span>{{ __('WhatsApp account') }}:
                <x-filament::link :href="\App\Filament\Pages\WhatsappAccountDetails::getUrl(['account' => $account->id])"><bdi>{{ $account->name }}</bdi></x-filament::link></span>
            <span>{{ __('Time zone') }}: <bdi dir="ltr">{{ $number->timezone }}</bdi></span>
            <x-slot name="actions">
                @if ($connection?->token_id && ! $account->isSuspended())
                    {{ $button('test_connection', ['connection' => $connection->id]) }}
                @endif
                {{ $button('edit_number', ['number' => $number->id]) }}
                @if ($number->status === 'active')
                    {{ $button('pause_number', ['number' => $number->id]) }}
                @elseif ($number->status === 'paused')
                    {{ $button('resume_number', ['number' => $number->id]) }}
                @endif
                {{ $button($number->status === 'disconnected' ? 'reconnect_number' : 'disconnect_number', ['number' => $number->id]) }}
            </x-slot>
        </x-channels.row>
    </x-filament::section>

    <x-filament::section :heading="__('Steps')" :description="__(':done of :all steps', ['done' => count(array_filter($number->steps)), 'all' => count($number->steps)])">
        @include('filament.pages.channels.steps', ['steps' => $number->steps])
        @if ($number->steps['number'] && ! $number->steps['registered'] || $registration['waiting'] || $registration['last'])
            <x-channels.row :name="__('Register the number')" key="registration">
                @if ($registration['waiting'])
                    <span>{{ __('Asking Meta…') }}</span>
                @elseif ($registration['last'])
                    <span>{{ \App\Support\MetaWords::registered($registration['last']->code) }} · {{ $registration['last']->answered_at->diffForHumans() }}</span>
                @endif
                @unless ($number->steps['registered'])
                    <span>{{ __(':count of 10 tries left', ['count' => $tries['left']]) }}</span>
                    <x-slot name="actions">{{ $button('register_number', ['number' => $number->id]) }}</x-slot>
                @endunless
            </x-channels.row>
        @endif
    </x-filament::section>

    <x-filament::section :heading="__('Receiving and sending')">
        @foreach ($cards as $card)
            <x-channels.row :name="$card['app']->name" :key="'app-'.$card['app']->id">
                @if ($card['managed'])
                    <x-slot name="below">
                        @foreach ($card['addresses'] as ['address' => $address])
                            @include('filament.pages.channels.receiving')
                        @endforeach
                    </x-slot>
                @else
                    <span>{{ __('Receiving messages') }}: {{ $number->ready->receiving ? __('On') : __('Off') }}</span>
                    <span>{{ __('Managed by the platform') }}</span>
                @endif
            </x-channels.row>
        @endforeach
        <x-channels.row :name="__('Sending messages')" key="sending">
            <x-slot name="badges">
                <x-filament::badge :color="$number->sending_enabled ? 'success' : 'gray'">{{ $number->sending_enabled ? __('On') : __('Off') }}</x-filament::badge>
            </x-slot>
            <x-slot name="actions">{{ $button('switch_sending', ['number' => $number->id, 'on' => ! $number->sending_enabled]) }}</x-slot>
        </x-channels.row>
    </x-filament::section>

    <x-filament::section :heading="__('Test message')">
        <div style="display: flex; flex-wrap: wrap; align-items: center; gap: 0.5rem 1rem;">
            @if ($whyNot)
                <span>{{ $whyNot }}</span>
            @else
                {{ $button('send_test_message', [], false) }}
            @endif
            @if ($testMessage)
                <x-filament::badge data-test-message :color="$testMessage::COLORS[$testMessage->state]">{{ __($testMessage::STATES[$testMessage->state]) }}</x-filament::badge>
                @if ($testMessage->reason)
                    <span>{{ $testMessage->reason }}</span>
                @endif
                @foreach ($testMessage->times as $state => $time)
                    <span style="font-size: 0.875rem;">{{ __($testMessage::STATES[$state]) }}: <bdi dir="ltr">{{ \App\Support\ChannelStatus::time($time) }}</bdi></span>
                @endforeach
            @endif
        </div>
    </x-filament::section>

    <x-filament::section :heading="__('Last 24 hours')">
        <dl data-last-day style="display: grid; grid-template-columns: max-content 1fr; gap: 0.25rem 1rem;">
            @foreach (['in' => __('Messages received'), 'files' => __('Files received'), 'out' => __('Replies')] as $part => $name)
                <dt style="font-weight: 600;">{{ $name }}</dt>
                <dd>{{ \App\Support\ChannelStatus::lastDay($part, $lastDay[$part]) }}</dd>
            @endforeach
        </dl>
    </x-filament::section>

    <x-filament::section :heading="__('Meta says')">
        <div style="display: grid; gap: 0.5rem;">
            @include('filament.pages.channels.answer')
            @if ($meta)
                <div style="display: flex; flex-wrap: wrap; align-items: center; gap: 0.25rem 1rem;">
                    @if (filled($meta->verified_name))
                        <bdi>{{ $meta->verified_name }}</bdi>
                    @endif
                    @include('filament.pages.channels.in-meta')
                </div>
            @endif
        </div>
    </x-filament::section>
</x-filament-panels::page>
