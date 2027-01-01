{{-- One app through which an account is connected (022 A7), and what Meta says to its access token (023 R2, C3, C5). --}}
@php($answer = $overview->answer($connection))
<x-channels.row :name="$overview->app($connection->app_id)->name" :key="'connection-'.$connection->id" nested>
    <x-slot name="badges">
        @if ($connection->for_sending)
            <x-filament::badge color="info">{{ __('Sends through this app') }}</x-filament::badge>
        @else
            <x-filament::badge color="gray">{{ __('Receives only') }}</x-filament::badge>
        @endif
        @if ($answer->isBlocked())
            <x-filament::badge color="danger">{{ __('Blocked by WhatsApp') }}</x-filament::badge>
        @endif
    </x-slot>
    <span>{{ __('Access token') }}: <bdi dir="auto">{{ $overview->tokenName($connection->token_id) }}</bdi></span>
    @include('filament.pages.channels.answer', ['answer' => $answer])
    <x-slot name="actions">
        @if (! $account->isConfirmed() && $answer->confirms())
            {{ $button('connect_account', ['account' => $account->id, 'waba_id' => $account->waba_id]) }}
        @endif
        @if ($account->in_use && $answer->isGood() && ! $answer->isSubscribed())
            {{ $button('subscribe_again', ['connection' => $connection->id]) }}
        @endif
        @if ($connection->token_id && ! $account->isSuspended())
            {{ $button('test_connection', ['connection' => $connection->id]) }}
        @endif
        {{ $button('choose_token', ['connection' => $connection->id]) }}
        @unless ($connection->for_sending)
            {{ $button('send_through_app', ['connection' => $connection->id]) }}
        @endunless
        {{ $button('end_connection', ['connection' => $connection->id]) }}
    </x-slot>
</x-channels.row>
