-module(vm_suite).
-export([main/0]).

main() ->
    ok = io:setopts(standard_io, [binary]),
    Input = iolist_to_binary(chunks([])),
    [Name | Rest] = binary:split(Input, [<<" ">>, <<"\n">>], [global, trim_all]),
    [N | Numbers] = [binary_to_integer(B) || B <- Rest],
    io:format("~B~n", [solve(Name, N, Numbers)]).

chunks(Acc) ->
    case file:read(standard_io, 65536) of
        {ok, B} -> chunks([B|Acc]);
        eof -> lists:reverse(Acc)
    end.

solve(<<"lis">>, _, Values) -> lis(Values, #{}, 0);
solve(<<"components">>, _, [_|Edges]) -> union(Edges, #{}, #{}, 0);
solve(<<"dag">>, _, [_|Edges]) ->
    maps:fold(fun(V, D, Sum) -> Sum + (V+1)*D end, 0, relax(Edges, #{0=>0})).

lis([], _, Len) -> Len;
lis([X|R], T, Len) ->
    I = lower(T, X, 0, Len),
    lis(R, T#{I=>X}, max(Len, I+1)).

lower(_, _, Lo, Lo) -> Lo;
lower(T, X, Lo, Hi) ->
    Mid = (Lo + Hi) div 2,
    case maps:get(Mid, T) < X of
        true -> lower(T, X, Mid+1, Hi);
        false -> lower(T, X, Lo, Mid)
    end.

root(X, Parents) ->
    case maps:find(X, Parents) of error -> X; {ok, P} -> root(P, Parents) end.

union([], _, _, Pairs) -> Pairs;
union([U,V|Edges], Parents, Sizes, Pairs) ->
    A = root(U, Parents), B = root(V, Parents),
    case A == B of
        true -> union(Edges, Parents, Sizes, Pairs);
        false ->
            X = maps:get(A, Sizes, 1), Y = maps:get(B, Sizes, 1),
            {Big,Small} = case X >= Y of true -> {A,B}; false -> {B,A} end,
            union(Edges, Parents#{Small=>Big}, Sizes#{Big=>X+Y}, Pairs+X*Y)
    end.

relax([], D) -> D;
relax([U,V,W|R], D) ->
    case maps:find(U, D) of
        error -> relax(R, D);
        {ok, Cost} -> relax(R, D#{V=>min(Cost+W, maps:get(V, D, Cost+W))})
    end.
