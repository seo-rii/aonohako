-module(managed_panel).
-export([main/0]).

read_all(Acc) ->
    case io:get_chars(standard_io, "", 65536) of
        eof -> iolist_to_binary(lists:reverse(Acc));
        Chunk -> read_all([Chunk | Acc])
    end.

weights([], _, _, Bits) -> Bits;
weights([W | More], Cap, Mask, Bits) when W =< Cap ->
    weights(More, Cap, Mask, (Bits bor (Bits bsl W)) band Mask);
weights([_ | More], Cap, Mask, Bits) ->
    weights(More, Cap, Mask, Bits).

subset([Cap, NumWeights, NumQueries | Rest]) ->
    {Weights, Queries} = lists:split(NumWeights, Rest),
    NumQueries = length(Queries),
    Bits = weights(Weights, Cap, (1 bsl (Cap + 1)) - 1, 1),
    [case Q =< Cap andalso ((Bits bsr Q) band 1) =:= 1 of
         true -> $1;
         false -> $0
     end || Q <- Queries].

add_neighbor(V, Neighbor, Graph) ->
    maps:update_with(V, fun(Adjacent) -> [Neighbor | Adjacent] end, [Neighbor], Graph).

edges(0, Rest, Graph) -> {Graph, Rest};
edges(N, [A, B | Rest], Graph) ->
    edges(N - 1, Rest, add_neighbor(B, A, add_neighbor(A, B, Graph))).

visit([], _, Seen) -> Seen;
visit([V | More], Graph, Seen) when is_map_key(V, Seen) -> visit(More, Graph, Seen);
visit([V | More], Graph, Seen) ->
    visit(maps:get(V, Graph) ++ More, Graph, Seen#{V => true}).

euler(Graph) when map_size(Graph) =:= 0 -> "YES";
euler(Graph) ->
    [Start | _] = maps:keys(Graph),
    Connected = map_size(visit([Start], Graph, #{})) =:= map_size(Graph),
    Odd = maps:fold(fun(_, Adjacent, Acc) -> Acc + length(Adjacent) rem 2 end, 0, Graph),
    case Connected andalso (Odd =:= 0 orelse Odd =:= 2) of
        true -> "YES";
        false -> "NO"
    end.

graphs(0, []) -> ok;
graphs(N, [_NumVertices, NumEdges | Tokens]) ->
    {Graph, More} = edges(NumEdges, Tokens, #{}),
    io:put_chars([euler(Graph), "\n"]),
    graphs(N - 1, More).

main() ->
    io:setopts(standard_io, [binary]),
    Tokens = binary:split(read_all([]), [<<" ">>, <<"\n">>], [global, trim_all]),
    [Mode | Raw] = Tokens,
    Input = lists:map(fun binary_to_integer/1, Raw),
    case Mode of
        <<"bits">> -> io:put_chars([subset(Input), "\n"]);
        <<"euler">> -> [N | Rest] = Input, graphs(N, Rest)
    end.
