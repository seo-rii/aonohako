-module(vm_suite).
-export([main/0]).

-define(MOD, 1000000007).

main() ->
    ok = io:setopts(standard_io, [binary]),
    Bytes = iolist_to_binary(read_chunks([])),
    [Name | Tokens] = binary:split(Bytes, [<<" ">>, <<"\n">>], [global, trim_all]),
    [N | Numbers] = [binary_to_integer(Token) || Token <- Tokens],
    io:format("~B~n", [solve(Name, N, Numbers)]).

read_chunks(Acc) ->
    case file:read(standard_io, 65536) of
        {ok, Chunk} -> read_chunks([Chunk | Acc]);
        eof -> lists:reverse(Acc)
    end.

solve(<<"rank">>, _, Items) -> rank(lists:sort(Items), 1, 0);
solve(<<"pairs">>, _, Items) -> pairs(Items, #{}, 0);
solve(<<"bfs">>, _, [_Count | Edges]) ->
    Graph = make_graph(Edges, #{}),
    search(queue:in({0, 0}, queue:new()), Graph, #{0 => true}, 0);
solve(<<"intervals">>, _, [Horizon | Rows]) ->
    Jobs = make_jobs(Rows, #{}),
    schedule(Horizon - 1, Jobs, #{Horizon => 0}, 0);
solve(<<"walk">>, _, Items) -> walk(Items, 1, 0, 0).

rank([], _, Acc) -> Acc rem ?MOD;
rank([X | Xs], I, Acc) -> rank(Xs, I + 1, Acc + X * I).

pairs([], _, Acc) -> Acc;
pairs([X | Xs], Counts, Acc) ->
    Seen = maps:get(X, Counts, 0),
    pairs(Xs, Counts#{X => Seen + 1}, Acc + Seen).

make_graph([], Graph) -> Graph;
make_graph([U, V | Rest], Graph) ->
    Edges = maps:get(U, Graph, []),
    make_graph(Rest, Graph#{U => [V | Edges]}).

search(Queue, Graph, Seen, Acc) ->
    case queue:out(Queue) of
        {empty, _} -> Acc rem ?MOD;
        {{value, {U, Dist}}, Tail} ->
            {NewTail, NewSeen} = lists:foldl(
                fun(V, {Q, S}) ->
                    case is_map_key(V, S) of
                        true -> {Q, S};
                        false -> {queue:in({V, Dist + 1}, Q), S#{V => true}}
                    end
                end, {Tail, Seen}, maps:get(U, Graph, [])),
            search(NewTail, Graph, NewSeen, Acc + (U + 1) * (Dist + 1))
    end.

make_jobs([], Jobs) -> Jobs;
make_jobs([Start, End, Value | Rest], Jobs) ->
    At = maps:get(Start, Jobs, []),
    make_jobs(Rest, Jobs#{Start => [{End, Value} | At]}).

schedule(-1, _, _, Score) -> Score;
schedule(Time, Jobs, Best, Next) ->
    Score = lists:foldl(fun({End, Value}, S) -> max(S, Value + maps:get(End, Best)) end,
                        Next, maps:get(Time, Jobs, [])),
    schedule(Time - 1, Jobs, Best#{Time => Score}, Score).

walk([], Current, _, _) -> Current;
walk([Mask | Rest], Current, Following, Last) ->
    A = case Mask band 1 of 0 -> 0; _ -> Current end,
    B = case Mask band 2 of 0 -> 0; _ -> Current end,
    C = case Mask band 4 of 0 -> 0; _ -> Current end,
    walk(Rest, (Following + A) rem ?MOD, (Last + B) rem ?MOD, C).
