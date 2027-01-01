{{-- 023 A, C: the switch of an address. While it is off, Meta gets an error and tries again. --}}
<x-channels.row :name="__('Receiving messages')" :key="'receiving-'.$address->id" nested>
    <x-slot name="badges">
        <x-filament::badge :color="$address->receiving ? 'success' : 'gray'">{{ $address->receiving ? __('On') : __('Off') }}</x-filament::badge>
    </x-slot>
    <x-slot name="actions">{{ $button('switch_receiving', ['address' => $address->id, 'on' => ! $address->receiving]) }}</x-slot>
</x-channels.row>
