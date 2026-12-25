# Imports
import chess
import random
import time

# -- Constants ------------------------------------------------------------------
PIECE_VALUES = {
        chess.PAWN: 1,
        chess.KNIGHT: 3,
        chess.BISHOP: 3,
        chess.ROOK: 5,
        chess.QUEEN: 9,
        chess.KING: 0
    }
PIECES = [chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN, chess.KING]
# Constants for TT flags
EXACT = 0
LOWER_BOUND = 1  # beta cutoff (score is at least this good for the side to move)
UPPER_BOUND = 2  # failed low (score is at most this good)
MAX_TIME = 15.0  # Maximum time allowed for the bot to make a move (in seconds)

# -- Global Variables ------------------------------------------------------------------
transposition_table = {}    # Transposition table to store previously evaluated positions; 
                            # Evaluation is stored as a tuple (score, flag, repetition_count, remaining_depth);
                            # Where flag indicates whether the score is exact, a lower bound, or an upper bound

deadline = float('inf')     # time.monotonic() value at which the search must stop


class SearchTimeout(Exception):
    pass


def check_time():
    if time.monotonic() >= deadline:
        raise SearchTimeout


# -- Main Functions ------------------------------------------------------------------
def get_move(board: chess.Board) -> chess.Move:
    #Find the best move to take based on a simple material evaluation
    global deadline
    deadline = time.monotonic() + MAX_TIME

    max_depth = 8  # Look <max_depth> plies ahead
    if is_endgame(board):
        max_depth = 12  # Look deeper in endgame

    moves = order_moves(board)
    best_move = moves[0] if moves else None  # always have a move to return
    search_board = board.copy()  # a timeout can leave this mid-search; the real board is untouched

    for depth in range(1, max_depth + 1):
        try:
            best_move = get_move_at_depth(search_board, depth, hint=best_move)
        except SearchTimeout:
            break  # keep the move from the last completed depth

    return best_move

def get_move_at_depth(board: chess.Board, depth: int, hint: chess.Move = None) -> chess.Move:
    # Get the best move at a specific depth
    # Initialize limits and trackers
    alpha = float('-inf')
    beta = float('inf')
    best_move = None
    best_value = float('-inf') if board.turn == chess.WHITE else float('inf')
    moves = order_moves(board)

    # Search previous best move first
    if hint is not None:
        moves = [hint] + [move for move in moves if move != hint]
    for move in moves:
        board.push(move)
        value = minimax(board, depth - 1, alpha, beta)  # Look <depth> plies ahead
        board.pop()

        # For white, maximize the value; for black, minimize it
        if board.turn == chess.WHITE:
            if value > best_value or best_move is None:
                best_value = value
                best_move = move
            alpha = max(alpha, best_value)
        else:
            if value < best_value or best_move is None:
                best_value = value
                best_move = move
            beta = min(beta, best_value)
    return best_move

# -- Helper Functions ------------------------------------------------------------------
def get_difference(board: chess.Board) -> int:
    #Simple material evaluation: +1 for each white piece, -1 for each black piece
    value = 0
    for piece_type in PIECE_VALUES:
        value += len(board.pieces(piece_type, chess.WHITE)) * PIECE_VALUES[piece_type]
        value -= len(board.pieces(piece_type, chess.BLACK)) * PIECE_VALUES[piece_type]
    return value

def minimax(board: chess.Board, depth: int, alpha: int, beta: int) -> int:
    check_time()
    # Minimax algorithm to evaluate the position after <depth> moves
    # Base case: if gameover, return the winner or draw
    if not any(board.legal_moves):
        return result_eval(board, depth)

    # Transposition values
    score = 0
    flag = None
    remaining_depth = depth

    if board.is_repetition(3) or board.is_insufficient_material():
        return 0

    key = board._transposition_key()
    entry = transposition_table.get(key)
    if entry is not None and entry[2] >= depth:
        score, flag, _ = entry
        if flag == EXACT:
            return score
        if flag == LOWER_BOUND:
            alpha = max(alpha, score)
        elif flag == UPPER_BOUND:
            beta = min(beta, score)
        if alpha >= beta:
            return score

    alpha_orig = alpha  # Save original alpha to determine flag at the end
    beta_orig = beta  # Save original beta to determine flag at the end
        
    # After transposition table lookup, check if the search should be terminated
    if depth == 0:
        return quiescence(board, alpha, beta)

    ordered_moves = order_moves(board)

    best = 0
    if board.turn == chess.WHITE:
        # Maximizing player (white)
        max_eval = float('-inf')
        # Evaluate each move and update the maximum evaluation
        for move in ordered_moves:
            board.push(move)
            eval = minimax(board, depth - 1, alpha, beta)
            board.pop()
            max_eval = max(max_eval, eval)
            alpha = max(alpha, max_eval)
            if beta <= alpha:
                break

        best = max_eval
    else:
        # Minimizing player (black)
        min_eval = float('inf')
        # Evaluate each move and update the minimum evaluation
        for move in ordered_moves:
            board.push(move)
            eval = minimax(board, depth - 1, alpha, beta)
            board.pop()
            min_eval = min(min_eval, eval)
            beta = min(beta, min_eval)
            if alpha >= beta:
                break
        
        best = min_eval

    # Determine and store flag
    if best <= alpha_orig:
        flag = UPPER_BOUND
    elif best >= beta_orig:
        flag = LOWER_BOUND
    else:
        flag = EXACT
    transposition_table[key] = (best, flag, depth)
    return best
    
def quiescence(board, alpha, beta):
    check_time()
    if not any(board.legal_moves):
        return result_eval(board, 0)
    in_check = board.is_check()
    white = board.turn == chess.WHITE

    if not in_check:  # you can't "stand pat" while in check
        stand_pat = get_difference(board)
        if white:
            if stand_pat >= beta:
                return beta
            alpha = max(alpha, stand_pat)
        else:
            if stand_pat <= alpha:
                return alpha
            beta = min(beta, stand_pat)

    # In check: every evasion. Otherwise: captures only. Best captures first.
    moves = [m for m in order_moves(board) if in_check or board.is_capture(m)]
    for move in moves:
        board.push(move)
        score = quiescence(board, alpha, beta)
        board.pop()
        if white:
            if score >= beta:
                return beta
            alpha = max(alpha, score)
        else:
            if score <= alpha:
                return alpha
            beta = min(beta, score)
    return alpha if white else beta

def order_moves(board, killer_moves=None):
    # Order moves to improve alpha-beta pruning efficiency: captures first, then others
    def priority(move):
        # If the move is a capture, prioritize it
        if board.is_capture(move):
            victim = board.piece_at(move.to_square)
            attacker = board.piece_at(move.from_square)
            if victim is not None and attacker is not None:
                # MVV-LVA, scaled up so captures always beat quiet moves
                return -(1000 + PIECE_VALUES[victim.piece_type] * 10
                         - PIECE_VALUES[attacker.piece_type])
            else:
                # en passant: victim isn't on to_square
                return -(1000 + PIECE_VALUES[chess.PAWN] * 10
                         - PIECE_VALUES[attacker.piece_type])

        # Killer move heuristic: moves that caused cutoffs at this depth before
        if killer_moves and move in killer_moves:
            return -500

        # Quiet move heuristics
        score = 0
        if move.promotion:
            score -= 800  # promotions are usually strong

        # Prefer moves toward the center (cheap proxy for "active" moves)
        to_file = chess.square_file(move.to_square)
        to_rank = chess.square_rank(move.to_square)
        center_dist = abs(3.5 - to_file) + abs(3.5 - to_rank)
        score += center_dist  # smaller distance = more negative = higher priority

        return score

    return sorted(board.legal_moves, key=priority)

def result_eval(board: chess.Board, remaining_depth: int) -> int:
    # Evaluate the result of the game (checkmate or stalemate)
    if board.is_checkmate():
        return 1000+remaining_depth if board.turn == chess.BLACK else -(1000+remaining_depth)
    if board.is_stalemate():
        return 0
    return get_difference(board)

def is_endgame(board: chess.Board) -> bool:
    # Check if the game is in endgame
    value = 0
    for piece in board.piece_map().values():
        if piece.piece_type in PIECES:
            value += 1
    return value < 13  # Simple endgame check based on piece count