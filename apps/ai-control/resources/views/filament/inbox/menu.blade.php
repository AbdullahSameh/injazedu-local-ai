{{-- CM-M3 C7, Files M1, M6: what else can be done with a message. Whoever may reply marks a file, in any conversation. To change a mark or take it away has its own
     permission. Filament's menu opens, closes and is used by keyboard. Its entries are written out here: there can be fifty menus, and with entries as components a
     drawing takes two thirds longer than without any menu. --}}
@php
    $does = array_diff_key(['identity_document' => __('Mark as identity document'), 'payment_receipt' => __('Mark as payment receipt')], [$file->mark => null])
        + ($file->mark === null ? [] : ['' => __('Remove the mark')]);
@endphp
<x-filament::dropdown class="inbox-acts" placement="bottom-start" shift wire:key="acts-{{ $item->key }}-{{ $file->mark }}">
    <x-slot name="trigger">
        <button type="button" class="inbox-press" aria-label="{{ __('Actions') }}"><span aria-hidden="true">⋯</span></button>
    </x-slot>
    <div class="fi-dropdown-list">
        @foreach ($does as $mark => $words)
            <button type="button" class="fi-dropdown-list-item" role="menuitem" tabindex="-1" data-marks="{{ $mark }}" data-file-number="{{ $file->number }}"><span class="fi-dropdown-list-item-label">{{ $words }}</span></button>
        @endforeach
    </div>
</x-filament::dropdown>
