{{-- 023 R3: what a person decided and what Meta says are two facts, so they are two badges. --}}
<x-filament::badge :color="['active' => 'success', 'paused' => 'warning', 'restricted' => 'danger'][$number->status] ?? 'gray'">{{ $number->stateLabel() }}</x-filament::badge>
@if ($number->ready->number_blocked || $number->ready->account_blocked)
    <x-filament::badge color="danger">{{ __('Blocked by WhatsApp') }}</x-filament::badge>
@endif
