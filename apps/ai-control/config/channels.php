<?php

return [
    /*
     | The base of every webhook address that the panel shows (PF-M4b, specs/022 contracts/webhook-addresses.md A1). It is the public
     | name of `ai-ingress`, which nginx forwards.
     */
    'webhook_base_url' => env('WEBHOOK_BASE_URL', 'https://hooks.injazedu.co'),
];
