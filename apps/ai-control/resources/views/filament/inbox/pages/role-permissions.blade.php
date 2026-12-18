<x-filament-panels::page>
    <div class="fi-ta-ctn">
        <div class="fi-ta-content-ctn w-full">
            <table class="fi-ta-table">
                <thead>
                    <tr>
                        <th scope="col" class="fi-ta-header-cell">{{ __('Capability') }}</th>
                        @foreach ($roles as $role => $name)
                            <th scope="col" id="role-{{ $role }}" class="fi-ta-header-cell">{{ $name }}</th>
                        @endforeach
                        <th scope="col" class="fi-ta-header-cell">{{ __('Defaults') }}</th>
                    </tr>
                </thead>
                <tbody>
                    @foreach ($capabilities as $key => $pairs)
                        @php
                            $pairs = $pairs->keyBy('role');
                            $label = __($pairs->first()->label);
                        @endphp
                        <tr wire:key="permission-{{ $key }}">
                            <th scope="row" id="cap-{{ $key }}" class="fi-ta-header-cell" dir="auto">{{ $label }}</th>
                            @foreach ($roles as $role => $name)
                                @php($granted = $pairs->get($role)?->granted)
                                <td class="fi-ta-header-cell">
                                    @if ($granted === null)
                                        {{ __('Not available') }}
                                    @elseif (in_array($role, $editable, true))
                                        <button type="button" role="switch"
                                            aria-labelledby="cap-{{ $key }} role-{{ $role }}"
                                            aria-checked="{{ $granted ? 'true' : 'false' }}"
                                            wire:click="setPermission('{{ $role }}', '{{ $key }}', {{ $granted ? 'false' : 'true' }})"
                                            wire:loading.attr="disabled"
                                            @class([
                                                'fi-toggle',
                                                'fi-toggle-on' => $granted,
                                                'fi-toggle-off' => ! $granted,
                                                ...\Filament\Support\get_component_color_classes(
                                                    \Filament\Support\View\Components\ToggleComponent::class,
                                                    $granted ? 'primary' : 'gray',
                                                ),
                                            ])
                                        ><span aria-hidden="true"></span></button>
                                    @else
                                        {{ $granted ? __('Granted') : __('Not granted') }}
                                    @endif
                                </td>
                            @endforeach
                            <td class="fi-ta-header-cell">
                                @foreach ($roles as $role => $name)
                                    @php($default = $pairs->get($role)?->default_granted)
                                    <div>{{ __(':role — :state', [
                                        'role' => $name,
                                        'state' => $default === null ? __('Not available') : ($default ? __('Granted') : __('Not granted')),
                                    ]) }}</div>
                                @endforeach
                            </td>
                        </tr>
                    @endforeach
                </tbody>
                <tfoot>
                    <tr>
                        <td></td>
                        @foreach ($roles as $role => $name)
                            <td class="fi-ta-header-cell">
                                @if (in_array($role, $editable, true))
                                    <x-filament::button color="gray" size="sm"
                                        aria-label="{{ __('Back to defaults for :role', ['role' => $name]) }}"
                                        wire:click="resetToDefaults('{{ $role }}')">
                                        {{ __('Back to defaults') }}
                                    </x-filament::button>
                                @endif
                            </td>
                        @endforeach
                        <td></td>
                    </tr>
                </tfoot>
            </table>
        </div>
    </div>
</x-filament-panels::page>
