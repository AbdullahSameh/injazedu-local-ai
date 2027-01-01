@if ($account->isSuspended())
    <x-filament::badge color="danger">{{ __('Account suspended') }}</x-filament::badge>
@else
    <x-filament::badge :color="$account->isConfirmed() ? 'success' : 'warning'">{{ $account->isConfirmed() ? __('Confirmed') : __('Not confirmed yet') }}</x-filament::badge>
@endif
