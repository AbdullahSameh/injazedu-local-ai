{{--
    023 R2: what Meta says through one connection, with its time, and what the last try brought. `$answer` is an
    `App\Support\MetaAnswer`, or null for an account that has no app to send through.
--}}
<span>
    {{ __('Meta says') }}{{ $answer?->ago() ? " ({$answer->ago()})" : '' }}:
    <span style="{{ $answer?->isGood() ? '' : 'font-weight: 600;' }}">{{ $answer?->text() ?? __('Not asked yet') }}</span>
</span>
@if ($answer?->asking)
    <span>{{ __('Asking Meta…') }}</span>
@elseif ($answer?->lastTry())
    <span>{{ $answer->lastTry() }}</span>
@endif
